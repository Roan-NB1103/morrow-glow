#!/bin/sh
# Integration test of scripts/backup.sh and scripts/restore.sh (ADR-0010 plan B,
# rule 5 and the validation plan).
#
#   1. A Playground with Bronze loaded through day 5 (dlt ingestion).
#   2. keygen: the identity is 0600, the recipient holds only a public key,
#      nothing is overwritten, no identity inside the repository.
#      Files as the model editor saves them are put into its volume, with a
#      dbt model that does not belong into a backup.
#   3. Backup 1: one archive, mode 0600, no plaintext marker (a secret value,
#      catalog, Iceberg or Parquet strings) in it, no staging file left.
#   4. Backup 2 while a commit happens: the remaining days are loaded between
#      the catalog dump and the object copy (test seam).
#   5. Refusals: a running project (exit 2), a wrong identity, a changed byte,
#      the public key given as identity, the identity given as recipient; none
#      leaves a container, volume or network behind.
#   6. restore --verify of backup 1 passes and leaves nothing behind; the
#      original is untouched.
#   7. reset.sh --yes --secrets, then backup 2 restored into the same project:
#      the catalog names the metadata files it named at the catalog dump, the
#      ingestion finds the same rows and snapshots, both principals sign in;
#      a new sync loads the remaining days to the same rows as the original.
#   8. No secret value or private key in any log or output.
#
# Needs docker with compose, python3, curl; builds the pipeline image
# (MG_BUILD_CA_BUNDLE as for scripts/images.sh). Prints TAP-style lines; exits 1 if a
# check fails. Removes its projects, volumes and files at the end.
set -u
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
scripts=$dir/scripts
# Customers and products as change logs, which the shipped bronze.toml declares.
config=$repo/demo/generator/tests/small-cdc.toml
split=5
work=$(mktemp -d)
project="mg-bkr-$$"
failures=0

COMPOSE_PROJECT_NAME=$project
MG_COMPOSE_SECRETS_DIR=$work/secrets
MG_RUSTFS_S3_PORT=${MG_TEST_S3_PORT:-19860}
MG_LANDING_DIR=$work/landing
TMPDIR=$work/tmp
mkdir -p "$TMPDIR" "$work/out1" "$work/out2" "$work/keys" "$work/other-keys"
export COMPOSE_PROJECT_NAME MG_COMPOSE_SECRETS_DIR MG_RUSTFS_S3_PORT MG_LANDING_DIR TMPDIR

ok() { echo "ok - $1"; }
not_ok() {
  echo "not ok - $1"
  failures=$((failures + 1))
}
expect() { if [ "$2" = "$3" ]; then ok "$1"; else not_ok "$1 (got '$2', want '$3')"; fi; }
# same LABEL WANT GOT: the two files are equal; on a difference, show both (they hold no secret).
same() {
  if cmp -s "$2" "$3"; then
    ok "$1"
  else
    not_ok "$1"
    diff "$2" "$3" | head -n 20 | sed 's/^/#   /'
  fi
}
ingest() { "$repo/demo/ingestion/scripts/ingest.sh" "$@"; }
# leftovers: containers, volumes and networks of this test's projects.
leftovers() {
  for kind in "ps -a" "volume ls" "network ls"; do
    # shellcheck disable=SC2086
    docker $kind --format '{{.Label "com.docker.compose.project"}}'
  done | grep -c "^$project" || true
}
verify_leftovers() {
  for kind in "ps -a" "volume ls" "network ls"; do
    # shellcheck disable=SC2086
    docker $kind --format '{{.Label "com.docker.compose.project"}}'
  done | grep -c "^$project-verify-" || true
}

cleanup() {
  for p in $(for kind in "ps -a" "volume ls" "network ls"; do
    # shellcheck disable=SC2086
    docker $kind --format '{{.Label "com.docker.compose.project"}}'
  done | grep "^$project" | sort -u); do
    l="label=com.docker.compose.project=$p"
    docker ps -aq --filter "$l" | xargs -r docker rm -f -v >/dev/null 2>&1
    docker volume ls -q --filter "$l" | xargs -r docker volume rm >/dev/null 2>&1
    docker network ls -q --filter "$l" | xargs -r docker network rm >/dev/null 2>&1
  done
  [ -n "${MG_BACKUP_TEST_LOGS:-}" ] && mkdir -p "$MG_BACKUP_TEST_LOGS" && cp "$work"/*.log "$work"/*.json "$work"/*.txt "$MG_BACKUP_TEST_LOGS"/ 2>/dev/null
  rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# The helpers of the scripts under test, for catalog calls with this project's secrets.
# shellcheck source-path=SCRIPTDIR source=../backup/lib.sh
. "$dir/backup/lib.sh"
use_project

# catalog_state OUT: "namespace.table metadata-location" for every table, as mg_reader.
catalog_state() {
  t=$(token mg_reader MG_POLARIS_READER_SECRET)
  : >"$1"
  for ns in $(catalog_get "$t" /namespaces | python3 -I -c 'import json,sys; print(" ".join(".".join(n) for n in json.load(sys.stdin)["namespaces"]))'); do
    for tb in $(catalog_get "$t" "/namespaces/$ns/tables" | python3 -I -c 'import json,sys; print(" ".join(i["name"] for i in json.load(sys.stdin)["identifiers"]))'); do
      printf '%s.%s %s\n' "$ns" "$tb" "$(catalog_get "$t" "/namespaces/$ns/tables/$tb" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["metadata-location"])')" >>"$1"
    done
  done
  t=
  sort -o "$1" "$1"
}
# bronze_state OUT [rows]: each Bronze table's rows and snapshot (or rows only), from the ingestion's status.
bronze_state() {
  ingest status >"$work/status.json" 2>>"$work/status.log"
  python3 -I -c 'import json,sys; t=json.load(open(sys.argv[1]))["tables"]; print(json.dumps({k: (v["rows"] if sys.argv[2] == "rows" else v) for k, v in t.items()}, sort_keys=True))' \
    "$work/status.json" "${2:-all}" >"$1" 2>/dev/null
}
signs_in() {
  for c in mg_writer:MG_POLARIS_WRITER_SECRET mg_reader:MG_POLARIS_READER_SECRET \
    dev_writer:MG_POLARIS_DEV_WRITER_SECRET dev_reader:MG_POLARIS_DEV_READER_SECRET \
    staging_writer:MG_POLARIS_STAGING_WRITER_SECRET staging_reader:MG_POLARIS_STAGING_READER_SECRET \
    prod_writer:MG_POLARIS_PROD_WRITER_SECRET prod_reader:MG_POLARIS_PROD_READER_SECRET; do
    [ -n "$(token "${c%%:*}" "${c#*:}")" ] && printf '%s ' "${c%%:*}"
  done
}
start() { "$scripts/compose.sh" up -d --wait --wait-timeout 240 >>"$work/up.log" 2>&1 && "$scripts/compose.sh" wait lakehouse-bootstrap >>"$work/up.log" 2>&1; }

echo "# Backup and restore test (project $project, config $(basename "$config"), split after day $split)"

# 1. The pipeline image, the Playground and Bronze through day $split.
if "$scripts/images.sh" pipeline >"$work/build.log" 2>&1; then
  ok "pipeline image built: the ingestion's packages match requirements.txt's hashes"
else
  not_ok "pipeline image built from requirements.txt with hashes"
  sed 's/^/#   /' "$work/build.log"
  exit 1
fi
"$scripts/init-secrets.sh" >/dev/null
python3 -I "$repo/demo/generator/generate.py" generate --config "$config" --out "$MG_LANDING_DIR" --through-day "$split" >/dev/null
chmod -R a+rX "$MG_LANDING_DIR"
if start && ingest sync >"$work/sync1.log" 2>&1; then
  ok "original: stack up, Bronze loaded through day $split"
else
  not_ok "original: stack up and Bronze loaded"
  tail -n 5 "$work/up.log" "$work/sync1.log" | sed 's/^/#   /'
  exit 1
fi
catalog_state "$work/catalog1.txt"
bronze_state "$work/bronze1.json"
echo "# original: $(wc -l <"$work/catalog1.txt" | tr -d ' ') tables"

# What people save in the model editor; build/ is made from it.
mkdir -p "$work/saved/models/silver" "$work/saved/models/previous/gold" "$work/saved/models/pipelines" \
  "$work/saved/models/meanings/silver" "$work/saved/models/metrics" "$work/saved/models/previous/metrics" "$work/saved/models/charts"
echo 'select 1 as order_id' >"$work/saved/models/silver/my_orders.sql"
echo '{"key": ["order_id"], "check": null}' >"$work/saved/models/silver/my_orders.json"
echo 'select 1 as one' >"$work/saved/models/previous/gold/total.sql"
echo '{"tables": ["silver.my_orders"]}' >"$work/saved/models/pipelines/mine.json"
echo '{"key": ["order_id"], "date_column": null, "group_by": [], "links": []}' >"$work/saved/models/meanings/silver/my_orders.json"
echo '{"label": "Mine"}' | tee "$work/saved/models/metrics/mine.json" >"$work/saved/models/previous/metrics/mine.json"
echo '{"name": "My chart"}' >"$work/saved/models/charts/0123456789ab.json"
models_state() { (cd "$1/models" && find . -type f -exec sha256sum {} + | sort); }
models_state "$work/saved" >"$work/models1.txt"
mkdir "$work/saved/models/build"
echo '{{ run_query("select 1") }}' >"$work/saved/models/build/silver__my_orders.sql"
docker volume create "${project}_$MODELS_VOLUME" >/dev/null
mkdir "$work/none" && models_save "$work/none" && [ -z "$(ls "$work/none/models")" ] &&
  ok "saved models: an empty volume is no error" || not_ok "saved models: an empty volume is no error"
docker volume rm "${project}_$MODELS_VOLUME" >/dev/null
models_restore "$work/saved" || not_ok "saved models: put into the volume"

# 2. Keys.
identity=$work/keys/identity.txt
recipient=$MG_COMPOSE_SECRETS_DIR/backup-recipient.txt
"$scripts/backup.sh" keygen "$identity" >"$work/keygen.log" 2>&1
expect "keygen: exit 0" "$?" 0
expect "keygen: the identity is mode 0600 and holds a private key" \
  "$(stat -c %a "$identity"):$(grep -c '^AGE-SECRET-KEY-' "$identity")" 600:1
expect "keygen: the recipient file holds one public key and no private key" \
  "$(grep -c '^age1' "$recipient"):$(grep -c 'AGE-SECRET-KEY' "$recipient")" 1:0
before=$(sha256 "$identity")
"$scripts/backup.sh" keygen "$identity" >"$work/keygen-again.log" 2>&1
expect "keygen: an existing identity is not overwritten" "$?:$(sha256 "$identity")" "1:$before"
"$scripts/backup.sh" keygen "$repo/data/local/identity-test-$$.txt" --recipient "$work/keys/r.txt" >"$work/keygen-repo.log" 2>&1
expect "keygen: no identity inside the repository" "$?:$([ -e "$repo/data/local/identity-test-$$.txt" ] && echo written)" "1:"
"$scripts/backup.sh" keygen "$work/other-keys/identity.txt" --recipient "$work/other-keys/recipient.txt" >"$work/keygen-other.log" 2>&1

# 3. Backup 1.
"$scripts/backup.sh" create "$work/out1" >"$work/backup1.log" 2>&1
expect "backup 1: exit 0" "$?" 0
archive1=$(find "$work/out1" -name 'morrow-glow-*.tar.age')
expect "backup 1: one archive, mode 0600, nothing else in the output directory" \
  "$(printf '%s\n' "$archive1" | grep -c .):$(stat -c %a "$archive1" 2>/dev/null):$(find "$work/out1" -mindepth 1 | wc -l | tr -d ' ')" 1:600:1
expect "backup 1: no staging file left under TMPDIR" "$(find "$TMPDIR" -mindepth 1 | wc -l | tr -d ' ')" 0
# Markers: every secret value, and strings that the catalog dump, Iceberg
# metadata and Parquet files contain. Long ones only: an encrypted archive is
# random bytes, so Parquet's own 4-byte mark PAR1 turns up in about one of
# 7,000 archives of this size (0.6 MB) and failed this test on 2026-12-30.
sed -n 's/^[A-Z_]*=//p' "$MG_COMPOSE_SECRETS_DIR/compose.env" >"$work/markers"
printf '%s\n' polaris_schema format-version 'parquet-cpp-arrow version' >>"$work/markers"
age_decrypt "$identity" <"$archive1" >"$work/plain1.tar" 2>/dev/null
expect "control: the decrypted archive holds every marker" "$(while IFS= read -r marker; do
  grep -qaF -e "$marker" "$work/plain1.tar" || echo missing
done <"$work/markers")" ""
expect "backup 1: no marker in the encrypted archive" "$(grep -caF -f "$work/markers" "$archive1")" 0
rm -f "$work/plain1.tar"

# 4. Backup 2, with a commit between the catalog dump and the object copy.
python3 -I "$repo/demo/generator/generate.py" generate --config "$config" --out "$MG_LANDING_DIR" >/dev/null
chmod -R a+rX "$MG_LANDING_DIR"
MG_BACKUP_TEST_AFTER_CATALOG="'$repo/demo/ingestion/scripts/ingest.sh' sync >'$work/sync-during.log' 2>&1" \
  "$scripts/backup.sh" create "$work/out2" >"$work/backup2.log" 2>&1
expect "backup 2: exit 0" "$?" 0
archive2=$(find "$work/out2" -name 'morrow-glow-*.tar.age')
catalog_state "$work/catalog2.txt"
bronze_state "$work/bronze2-rows.json" rows
expect "backup 2: the remaining days were committed during the backup (the catalog moved on)" \
  "$(cmp -s "$work/catalog1.txt" "$work/catalog2.txt" && echo same || echo moved)" moved
# Tables created by that commit: their files are in the archive, but not in its catalog.
cut -d ' ' -f 1 "$work/catalog1.txt" >"$work/names1.txt"
grep -vF -f "$work/names1.txt" "$work/catalog2.txt" | sed 's|^[^ ]* s3://\(.*\)/metadata/[^/]*$|\1|' >"$work/new-table-dirs.txt"
expect "backup 2: the commit created a table ($(tr '\n' ' ' <"$work/new-table-dirs.txt"))" \
  "$([ -s "$work/new-table-dirs.txt" ] && echo yes)" yes

# 5. Refusals.
"$scripts/restore.sh" --identity "$identity" "$archive2" >"$work/restore-running.log" 2>&1
expect "restore into the running project: refused with exit 2, nothing changed" \
  "$?:$(catalog_state "$work/catalog-check.txt"; cmp -s "$work/catalog2.txt" "$work/catalog-check.txt" && echo same)" 2:same
"$scripts/restore.sh" --verify --identity "$work/other-keys/identity.txt" "$archive2" >"$work/restore-wrong-key.log" 2>&1
expect "wrong identity: refused, nothing created" "$?:$(grep -c 'cannot decrypt' "$work/restore-wrong-key.log"):$(verify_leftovers)" 1:1:0
cp "$archive2" "$work/tampered.tar.age"
size=$(wc -c <"$archive2")
printf '\377' | dd of="$work/tampered.tar.age" bs=1 seek=$((size / 2)) conv=notrunc 2>/dev/null
"$scripts/restore.sh" --verify --identity "$identity" "$work/tampered.tar.age" >"$work/restore-tampered.log" 2>&1
expect "one changed byte: refused, nothing created" "$?:$(verify_leftovers)" 1:0
"$scripts/restore.sh" --verify --identity "$recipient" "$archive2" >"$work/restore-recipient.log" 2>&1
expect "public key given as identity: refused with exit 2" "$?" 2
"$scripts/backup.sh" create "$work/out1" --recipient "$identity" >"$work/backup-identity.log" 2>&1
expect "private key given as recipient: refused" "$?:$(grep -c 'holds a private key' "$work/backup-identity.log")" 1:1

# 6. restore --verify of backup 1.
"$scripts/restore.sh" --verify --identity "$identity" "$archive1" >"$work/verify.log" 2>&1
expect "restore --verify of backup 1: exit 0" "$?" 0
expect "restore --verify: nothing left behind, original untouched" \
  "$(verify_leftovers):$(catalog_state "$work/catalog-check.txt"; cmp -s "$work/catalog2.txt" "$work/catalog-check.txt" && echo same)" 0:same
tail -n 1 "$work/verify.log" | sed 's/^/# /'

# 7. Delete the original, restore backup 2 into the same project.
"$scripts/reset.sh" --yes --secrets >"$work/reset.log" 2>&1
expect "original deleted: nothing of the project left, no secrets file" \
  "$(leftovers):$([ -e "$MG_COMPOSE_SECRETS_DIR/compose.env" ] && echo secrets)" 0:
"$scripts/restore.sh" --identity "$identity" "$archive2" >"$work/restore.log" 2>&1
expect "restore of backup 2: exit 0" "$?" 0
tail -n 1 "$work/restore.log" | sed 's/^/# /'
expect "restored: the files of the tables created after the catalog dump are not put back" \
  "$(while read -r d; do grep -qF "\"$d\"" "$work/restore.log" || echo "$d"; done <"$work/new-table-dirs.txt")" ""
catalog_state "$work/catalog-restored.txt"
same "restored: the catalog names the metadata files of the catalog dump ($(wc -l <"$work/catalog1.txt" | tr -d ' ') tables)" \
  "$work/catalog1.txt" "$work/catalog-restored.txt"
bronze_state "$work/bronze-restored.json"
same "restored: the ingestion finds the same rows and snapshots as at the catalog dump" \
  "$work/bronze1.json" "$work/bronze-restored.json"
expect "restored: the principals of every catalog sign in with the restored secrets" "$(signs_in)" \
  "mg_writer mg_reader dev_writer dev_reader staging_writer staging_reader prod_writer prod_reader "
mkdir "$work/restored" && models_save "$work/restored"
models_state "$work/restored" >"$work/models-restored.txt"
same "restored: the saved models, their keys, the pipelines, the metrics and the charts ($(wc -l <"$work/models1.txt" | tr -d ' ') files)" \
  "$work/models1.txt" "$work/models-restored.txt"
expect "restored: no dbt model from the archive, and the containers' user owns the volume" \
  "$(models_tool ro 'ls build 2>/dev/null; stat -c %u:%g:%a .')" "$MG_DAGSTER_UID:$MG_DAGSTER_GID:700"
ingest sync >"$work/sync-after.log" 2>&1
expect "restored: a new sync loads the remaining days" "$?" 0
bronze_state "$work/bronze-after-rows.json" rows
same "restored: then every Bronze table has the original's rows" "$work/bronze2-rows.json" "$work/bronze-after-rows.json"

# 8. No secret value or private key in any log.
sed -n 's/^[A-Z_]*=//p' "$MG_COMPOSE_SECRETS_DIR/compose.env" >"$work/secret-values"
grep -h '^AGE-SECRET-KEY-' "$identity" "$work/other-keys/identity.txt" >>"$work/secret-values"
expect "no secret value or private key in any log ($(wc -l <"$work/secret-values" | tr -d ' ') values, $(find "$work" -maxdepth 1 -name '*.log' | wc -l | tr -d ' ') logs)" \
  "$(cat "$work"/*.log | grep -cF -f "$work/secret-values")" 0

if [ "$failures" -ne 0 ]; then
  for f in "$work"/*.log; do
    echo "# --- $(basename "$f")"
    tail -n 5 "$f" | grep -vF -f "$work/secret-values" | sed 's/^/#   /'
  done
  echo "# $failures check(s) failed"
  exit 1
fi
echo "# all checks passed"
