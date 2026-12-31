#!/bin/sh
# Back up the Playground (ADR-0010 plan B): the secrets file, the Polaris
# catalog, every RustFS object and what people saved in the model editor, in
# one archive encrypted to an age public key.
# Usage:
#   scripts/backup.sh keygen IDENTITY_FILE [--recipient FILE]
#       Create an age key pair. The private key (identity) is written to
#       IDENTITY_FILE, which must not exist and must be outside this
#       repository; move it OFF this machine (password manager, offline
#       medium): restore needs it, backups do not. The public key (recipient)
#       is written to FILE, by default secrets/backup-recipient.txt.
#   scripts/backup.sh create OUT_DIR [--recipient FILE]
#       Write OUT_DIR/morrow-glow-PROJECT-YYYYMMDDTHHMMSSZ.tar.age (mode 0600).
#       OUT_DIR must be outside this repository. The Playground must be
#       running. Order: secrets file, catalog (pg_dump), then objects (rclone),
#       so every file the catalog names is in the archive.
# Needs docker with compose, python3, curl and sha256sum. The first run
# downloads age 1.4.0 from GitHub, checks it against backup/age.sha256 and
# builds the local image morrow-glow-age:1.4.0. Plaintext is staged in a private
# directory under TMPDIR and removed at exit. Exit 0 ok, 1 failure, 2 usage error.
set -eu
umask 077
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)

usage() {
  awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "$0" >&2
  exit 2
}
[ $# -ge 1 ] || usage
command=$1
shift
case $command in
  keygen | create) ;;
  -h | --help) awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "$0"; exit 0 ;;
  *) usage ;;
esac
target=
recipient_file=
while [ $# -gt 0 ]; do
  case $1 in
    --recipient) [ $# -ge 2 ] || usage; recipient_file=$2; shift 2 ;;
    -*) echo "error: unknown option $1" >&2; usage ;;
    *) [ -z "$target" ] || usage; target=$1; shift ;;
  esac
done
[ -n "$target" ] || usage

work=$(mktemp -d)
out_tmp=
cleanup() {
  rm -rf "$work"
  [ -z "$out_tmp" ] || rm -f "$out_tmp"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
# shellcheck source-path=SCRIPTDIR source=../backup/lib.sh
. "$dir/backup/lib.sh"
recipient_file=${recipient_file:-${MG_COMPOSE_SECRETS_DIR:-$dir/secrets}/backup-recipient.txt}

if [ "$command" = keygen ]; then
  identity=$(absolute "$target")
  recipient_file=$(absolute "$recipient_file")
  ! inside_repo "$identity" || die "$identity is inside the repository; write the private key somewhere you will move off this machine"
  [ ! -e "$identity" ] || die "$identity exists; not overwritten"
  [ ! -e "$recipient_file" ] || die "$recipient_file exists; not overwritten (remove it first to switch keys)"
  ensure_age
  age_keygen >"$work/identity" 2>"$work/keygen.log" || die "age-keygen failed: $(cat "$work/keygen.log")"
  age_keygen -y <"$work/identity" >"$work/recipient" || die "age-keygen -y failed"
  read_recipient "$work/recipient" >/dev/null
  mkdir -p "$(dirname -- "$recipient_file")"
  (set -C && cat "$work/identity" >"$identity") || die "cannot write $identity"
  chmod 600 "$identity"
  (set -C && cat "$work/recipient" >"$recipient_file") || die "cannot write $recipient_file"
  chmod 644 "$recipient_file"
  echo "Private key (identity): $identity"
  echo "  Move it off this machine now. Restore needs it; whoever holds it can read every backup."
  echo "Public key (recipient): $recipient_file"
  echo "  $(cat "$recipient_file")"
  exit 0
fi

# create
use_project
out_dir=$(CDPATH='' cd -- "$target" 2>/dev/null && pwd) || die "$target: no such directory"
! inside_repo "$out_dir" || die "$out_dir is inside the repository; write backups outside it so that they are never committed"
recipient=$(read_recipient "$recipient_file")
[ -f "$env_file" ] || die "$env_file not found; is this Playground set up?"
pg=$(dc ps --status running -q postgres)
[ -n "$pg" ] && [ -n "$(dc ps --status running -q rustfs)" ] ||
  die "PostgreSQL and RustFS of project $project must be running (scripts/compose.sh up -d --wait)"
ensure_age

stage=$work/stage
mkdir -p "$stage/objects"
cp "$env_file" "$stage/compose.env"
note "Backing up project $project: catalog"
docker exec "$pg" pg_dump -U postgres -d polaris -n polaris_schema -Fc >"$stage/polaris.dump" ||
  die "pg_dump of the Polaris database failed"
# Test seam for the ordering test (deployments/compose/tests/backup-restore.sh):
# a command run between the catalog dump and the object copy.
if [ -n "${MG_BACKUP_TEST_AFTER_CATALOG:-}" ]; then
  sh -c "$MG_BACKUP_TEST_AFTER_CATALOG" >&2 || die "MG_BACKUP_TEST_AFTER_CATALOG failed"
fi
note "Backing up project $project: objects"
rclone_conf "$work/rclone.conf"
rclone_run "$work/rclone.conf" "$stage/objects" copy rustfs: /data --stats 0 ||
  die "rclone copy of the RustFS objects failed"
rm -f "$work/rclone.conf"

note "Backing up project $project: saved models, pipelines and metrics"
models_save "$stage" || die "the saved models could not be copied"

tools=$(printf '{"age": "%s", "pg_dump": "%s", "rclone": "%s"}' "$AGE_VERSION" \
  "$(docker exec "$pg" pg_dump --version | sed 's/^pg_dump (PostgreSQL) //')" \
  "$(echo "$RCLONE_IMAGE" | sed 's/^[^:]*:\([^@]*\)@.*/\1/')")
name=morrow-glow-$project-$(date -u +%Y%m%dT%H%M%SZ).tar.age
[ ! -e "$out_dir/$name" ] || die "$out_dir/$name exists"
out_tmp=$(mktemp "$out_dir/.morrow-glow-backup.XXXXXX")
note "Backing up project $project: encrypting"
{
  python3 -I "$backup_dir/archive.py" pack "$stage" "$project" "$tools" 2>"$work/pack.out"
  echo $? >"$work/pack.status"
} | age_encrypt "$recipient" >"$out_tmp" || die "age encryption failed"
[ "$(cat "$work/pack.status")" = 0 ] || die "packing failed: $(cat "$work/pack.out")"
chmod 600 "$out_tmp"
mv "$out_tmp" "$out_dir/$name"
out_tmp=
echo "Backup written: $out_dir/$name"
echo "  $(cat "$work/pack.out")"
echo "  Copy it off this machine. Restore: scripts/restore.sh --identity IDENTITY_FILE $out_dir/$name"
