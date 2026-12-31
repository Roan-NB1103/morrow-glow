#!/bin/sh
# Restore a Playground backup made by scripts/backup.sh (ADR-0010 plan B).
# Usage: scripts/restore.sh [--verify] --identity IDENTITY_FILE ARCHIVE
#   (default)  restore into this Compose project (COMPOSE_PROJECT_NAME or
#              `name:` in compose.yaml). The project must be empty: no
#              containers, volumes or networks and no secrets file (run
#              scripts/reset.sh --yes --secrets first). The archive's secrets
#              file becomes the project's, so the old credentials keep working.
#   --verify   restore into a throwaway project with its own secrets directory
#              and S3 port, check it, then remove it. The running Playground is
#              not touched.
# The archive is decrypted and every file checked against its manifest before
# anything is created: a wrong key or a changed byte stops the restore there.
# Then: secrets file, PostgreSQL and RustFS, the Polaris database, the catalog
# (pg_restore), the objects (rclone copy, then rclone check), Polaris. Objects
# that no table of the restored catalogs references (files written after the
# catalog dump) are removed again, so that no writer revives them. Then the
# rest of the stack. Last, the writer and reader of every catalog (one per
# environment, and playground) must sign in, and every table must load as its
# catalog's reader and name a metadata file that was restored.
# Needs docker with compose, python3, curl and sha256sum, and free disk for two
# plaintext copies under TMPDIR. Exit 0 restored and checked, 1 failure,
# 2 usage error or project not empty (nothing changed).
set -eu
umask 077
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)

usage() {
  awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "$0" >&2
  exit 2
}
verify=0
identity=
archive=
while [ $# -gt 0 ]; do
  case $1 in
    --verify) verify=1; shift ;;
    --identity) [ $# -ge 2 ] || usage; identity=$2; shift 2 ;;
    -h | --help) awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "$0"; exit 0 ;;
    -*) echo "error: unknown option $1" >&2; usage ;;
    *) [ -z "$archive" ] || usage; archive=$1; shift ;;
  esac
done
[ -n "$identity" ] && [ -n "$archive" ] || usage
[ -f "$identity" ] || { echo "error: $identity: no such file" >&2; exit 2; }
[ -f "$archive" ] || { echo "error: $archive: no such file" >&2; exit 2; }

work=$(mktemp -d)
created=0
cleanup() {
  status=$?
  if [ "$verify" -eq 1 ] && [ "$created" -eq 1 ]; then
    dc down --volumes --remove-orphans >/dev/null 2>&1 || true
    label="label=com.docker.compose.project=$project"
    docker ps -aq --filter "$label" | xargs -r docker rm -f -v >/dev/null 2>&1 || true
    docker volume ls -q --filter "$label" | xargs -r docker volume rm >/dev/null 2>&1 || true
    docker network ls -q --filter "$label" | xargs -r docker network rm >/dev/null 2>&1 || true
  elif [ "$status" -ne 0 ] && [ "$created" -eq 1 ]; then
    echo "The restore stopped part way. Inspect with scripts/compose.sh ps and logs;" >&2
    echo "start over with scripts/reset.sh --yes --secrets." >&2
  fi
  rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
# shellcheck source-path=SCRIPTDIR source=../backup/lib.sh
. "$dir/backup/lib.sh"
identity=$(absolute "$identity")
grep -q 'AGE-SECRET-KEY-' "$identity" || { echo "error: $identity holds no age private key (identity)" >&2; exit 2; }

if [ "$verify" -eq 1 ]; then
  use_project
  project=$project-verify-$$
  COMPOSE_PROJECT_NAME=$project
  MG_COMPOSE_SECRETS_DIR=$work/secrets
  MG_RUSTFS_S3_PORT=$(python3 -I -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
  export COMPOSE_PROJECT_NAME MG_COMPOSE_SECRETS_DIR MG_RUSTFS_S3_PORT
fi
use_project

# 1. The target must be empty. Nothing is changed before this check passes.
label="label=com.docker.compose.project=$project"
found=$(
  docker ps -aq --filter "$label"
  docker volume ls -q --filter "$label"
  docker network ls -q --filter "$label"
)
if [ -n "$found" ] || [ -e "$env_file" ]; then
  echo "error: project $project is not empty (containers, volumes, networks or $env_file exist)." >&2
  echo "Nothing was changed. To replace it: scripts/reset.sh --yes --secrets, then restore again." >&2
  exit 2
fi

# 2. Decrypt and check every file before anything is created.
ensure_age
note "Decrypting $archive"
age_decrypt "$identity" <"$archive" >"$work/backup.tar" 2>"$work/age.err" ||
  die "cannot decrypt $archive (wrong identity, or the archive is damaged): $(head -n 1 "$work/age.err")"
mkdir "$work/stage"
summary=$(python3 -I "$backup_dir/archive.py" unpack "$work/backup.tar" "$work/stage") || die "$archive is not a valid backup"
rm -f "$work/backup.tar"
note "Archive checked: $summary"

# How long the services may take to become healthy: PostgreSQL and RustFS
# start in seconds; Polaris, a JVM, in about a minute (estimated).
DATA_START_TIMEOUT_SECONDS=120
CATALOG_START_TIMEOUT_SECONDS=240
# Lines of the Compose log shown when a start fails.
LOG_TAIL_LINES=3
# 3. Restore: secrets file, catalog, objects (ADR-0010 rule 2), then the stack.
created=1
mkdir -p "$(dirname -- "$env_file")"
chmod 700 "$(dirname -- "$env_file")"
(set -C && cat "$work/stage/compose.env" >"$env_file") || die "cannot write $env_file"
chmod 600 "$env_file"
# An archive of an older version lacks the secrets added since (for example the
# principals of each environment, ADR-0021): add them, keep every restored value.
MG_COMPOSE_SECRETS_DIR=$(dirname -- "$env_file") sh "$dir/scripts/init-secrets.sh" >"$work/init-secrets.log" 2>&1 ||
  die "cannot add the secrets this version needs to $env_file"
note "Restoring project $project: PostgreSQL and RustFS"
dc up -d --wait --wait-timeout "$DATA_START_TIMEOUT_SECONDS" postgres rustfs >"$work/up.log" 2>&1 || die "PostgreSQL and RustFS did not start: $(tail -n "$LOG_TAIL_LINES" "$work/up.log")"
if ! { dc up -d polaris-db-setup && dc wait polaris-db-setup; } >>"$work/up.log" 2>&1; then
  die "polaris-db-setup failed: $(tail -n "$LOG_TAIL_LINES" "$work/up.log")"
fi
note "Restoring project $project: catalog"
# The archive is not authenticated: whoever has the public key can make one.
# So the dump is restored as the unprivileged role polaris over TCP (the
# Unix socket admits only the superuser), not as the superuser, into the
# schema that polaris-db-setup created; the dump's CREATE SCHEMA entry is
# left out. (pg_restore --role would not do: RESET ROLE undoes it.)
pg=$(dc ps -q postgres)
docker exec -i "$pg" pg_restore -l <"$work/stage/polaris.dump" >"$work/toc.all" || die "cannot read the catalog dump"
grep -v '^[0-9]*; [0-9]* [0-9]* SCHEMA - polaris_schema ' "$work/toc.all" >"$work/toc" || true
docker exec -i "$pg" sh -c 'umask 077 && cat >/tmp/restore.toc' <"$work/toc" || die "cannot pass the restore list"
PGPASSWORD=$(secret MG_POLARIS_DB_PASSWORD) docker exec -i -e PGPASSWORD "$pg" \
  pg_restore -h 127.0.0.1 -U polaris -d polaris --no-owner --no-privileges --exit-on-error -L /tmp/restore.toc \
  <"$work/stage/polaris.dump" || die "pg_restore of the Polaris database failed"
docker exec "$pg" rm -f /tmp/restore.toc
note "Restoring project $project: objects"
rclone_conf "$work/rclone.conf"
rclone_run "$work/rclone.conf" "$work/stage/objects" copy /data rustfs: --stats 0 || die "rclone copy into RustFS failed"
rclone_run "$work/rclone.conf" "$work/stage/objects" check /data rustfs: --one-way --quiet ||
  die "rclone check: RustFS does not hold every restored object"
# Objects that the restored catalog does not reference are taken out again
# (backup/archive.py unreferenced): files of tables created after the catalog
# dump, and metadata files of the same or a later version than a table's current one. Polaris must run
# to load the tables, and it reads their metadata from RustFS.
note "Restoring project $project: catalog server"
if ! dc up -d --wait --wait-timeout "$CATALOG_START_TIMEOUT_SECONDS" polaris >>"$work/up.log" 2>&1; then
  die "Polaris did not start: $(tail -n "$LOG_TAIL_LINES" "$work/up.log")"
fi
catalog_tables "$work/tables.txt" || die "the restored catalog cannot be read"
# The catalogs the archive holds; the bootstrap adds those of a newer version.
cut -d ' ' -f 1 "$work/catalogs.txt" >"$work/archived-catalogs.txt"
mkdir "$work/lists"
python3 -I "$backup_dir/archive.py" unreferenced "$work/stage/objects" "$work/tables.txt" \
  >"$work/lists/unreferenced.txt" 2>"$work/unreferenced.out" || die "$(cat "$work/unreferenced.out")"
if [ -s "$work/lists/unreferenced.txt" ]; then
  rclone_run "$work/rclone.conf" "$work/lists" delete rustfs: --files-from-raw /data/unreferenced.txt --stats 0 ||
    die "rclone delete of the unreferenced objects failed"
  note "Not restored, as no table of the restored catalog references them: $(cat "$work/unreferenced.out")"
fi
rm -f "$work/rclone.conf"
note "Restoring project $project: saved models, pipelines and metrics"
# Only their text: the model editor makes the dbt models again when it starts.
models_restore "$work/stage" || die "the saved models could not be restored"
note "Restoring project $project: starting the stack"
if ! { dc up -d --wait --wait-timeout "$CATALOG_START_TIMEOUT_SECONDS" && dc wait lakehouse-bootstrap; } >>"$work/up.log" 2>&1; then
  die "the stack did not start: $(tail -n "$LOG_TAIL_LINES" "$work/up.log")"
fi

# 4. Check.
check_restored "$work/stage/objects" || die "the restored catalog failed its check"
tables=$(wc -l <"$work/tables.txt" | tr -d ' ')
if [ "$verify" -eq 1 ]; then
  echo "Verified: $archive restores into a new project; tables: $tables, each loads, those of the archived catalogs name a restored metadata file; the writer and reader of every catalog sign in. The throwaway project is removed."
else
  echo "Restored project $project from $archive: tables: $tables, each loads, those of the archived catalogs name a restored metadata file; the writer and reader of every catalog sign in."
fi
