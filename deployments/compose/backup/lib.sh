# Shared by scripts/backup.sh and scripts/restore.sh (ADR-0010 plan B).
# Sourced, not run. The caller sets $dir (deployments/compose) and $work (a
# private temporary directory it removes at exit), and calls use_project.
# shellcheck shell=sh disable=SC2154

AGE_VERSION=1.4.0
AGE_IMAGE=morrow-glow-age:$AGE_VERSION
# rclone 1.76.1, multi-arch index digest checked 2026-12-13 (docs/dependencies/inventory.toml).
RCLONE_IMAGE=rclone/rclone:1.76.1@sha256:62dae32d3bf7a5d665b6bdb184ae8a154f94a4ef3481de0172d9f25768166134
# The Playground's catalog before ADR-0021, kept until prod has its data.
CATALOG=playground
# How long one request to Polaris may take; it answers within a second on the
# Playground (estimated).
HTTP_TIMEOUT_SECONDS=10
backup_dir=$dir/backup
repo_dir=$(CDPATH='' cd -- "$dir/../.." && pwd)
# The container ports that compose.yaml uses (ADR-0022).
# shellcheck source=../../../config/defaults.env
. "$repo_dir/config/defaults.env"

die() {
  echo "error: $*" >&2
  exit 1
}
note() { echo "$*" >&2; }

# use_project: set $env_file and $project the way scripts/reset.sh does
# (COMPOSE_PROJECT_NAME, else `name:` in compose.yaml; MG_COMPOSE_SECRETS_DIR).
use_project() {
  env_file="${MG_COMPOSE_SECRETS_DIR:-$dir/secrets}/compose.env"
  project=$(dc config 2>/dev/null | sed -n 's/^name: //p' | head -n 1)
  [ -n "$project" ] || die "cannot read the Compose project name"
}
dc() {
  if [ -f "$env_file" ]; then set -- --env-file "$env_file" "$@"; else set -- --env-file /dev/null "$@"; fi
  # Shared constants (ADR-0022) before the secrets, which win.
  docker compose --progress quiet --project-directory "$dir" --env-file "$dir/../../config/defaults.env" -f "$dir/compose.yaml" "$@"
}
secret() { sed -n "s/^$1=//p" "$env_file"; }

# absolute PATH: PATH made absolute (its directory must exist).
absolute() {
  d=$(CDPATH='' cd -- "$(dirname -- "$1")" 2>/dev/null && pwd) || die "$(dirname -- "$1"): no such directory"
  printf '%s/%s\n' "${d%/}" "$(basename -- "$1")"
}
# inside_repo PATH: true if the absolute PATH is in this repository's working tree.
inside_repo() {
  case $1 in "$repo_dir" | "$repo_dir"/*) return 0 ;; *) return 1 ;; esac
}

sha256() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d ' ' -f 1 # the hash is the first field; 256 names the algorithm
}
pinned() { awk -v f="$1" '$2 == f { print $1 }' "$backup_dir/age.sha256"; }

# ensure_age: make sure the local image $AGE_IMAGE holds the pinned age
# binaries. Downloads the release tarball once (cached), checks it and both
# binaries against backup/age.sha256, and builds the image from them.
ensure_age() {
  case $(docker version --format '{{.Server.Arch}}' 2>/dev/null) in
    amd64 | x86_64) arch=amd64 ;;
    arm64 | aarch64) arch=arm64 ;;
    *) die "age $AGE_VERSION is pinned for linux-amd64 and linux-arm64 Docker hosts only" ;;
  esac
  want=$(pinned "linux-$arch/age")
  have=$(docker image inspect --format '{{ index .Config.Labels "io.morrow-glow.age.sha256" }}' "$AGE_IMAGE" 2>/dev/null) || have=
  # The image must also run as this user: one built before 2026-12-30 runs only as root.
  [ -n "$want" ] && [ "$have" = "$want" ] && age_docker "$AGE_IMAGE" --version >/dev/null 2>&1 && return 0

  tarball=age-v$AGE_VERSION-linux-$arch.tar.gz
  cache=${XDG_CACHE_HOME:-$HOME/.cache}/morrow-glow
  mkdir -p "$cache"
  if [ ! -f "$cache/$tarball" ] || [ "$(sha256 "$cache/$tarball")" != "$(pinned "$tarball")" ]; then
    note "Downloading age $AGE_VERSION ($tarball) from GitHub"
    curl -fsSL --proto '=https' --tlsv1.2 -o "$cache/$tarball.part" \
      "https://github.com/FiloSottile/age/releases/download/v$AGE_VERSION/$tarball" || die "cannot download $tarball"
    mv "$cache/$tarball.part" "$cache/$tarball"
  fi
  [ "$(sha256 "$cache/$tarball")" = "$(pinned "$tarball")" ] || die "$tarball: SHA-256 differs from backup/age.sha256"
  mkdir "$work/age-unpack" "$work/age-build"
  tar -xzf "$cache/$tarball" -C "$work/age-unpack" age/age age/age-keygen || die "cannot unpack $tarball"
  [ "$(sha256 "$work/age-unpack/age/age")" = "$want" ] &&
    [ "$(sha256 "$work/age-unpack/age/age-keygen")" = "$(pinned "linux-$arch/age-keygen")" ] ||
    die "the age binaries in $tarball differ from backup/age.sha256"
  cp "$work/age-unpack/age/age" "$work/age-unpack/age/age-keygen" "$work/age-build/"
  # The callers' umask 077 would leave the binaries to root alone; containers run as the invoking user.
  chmod a+rx "$work/age-build/age" "$work/age-build/age-keygen"
  cp "$backup_dir/Dockerfile.age" "$work/age-build/Dockerfile"
  docker build -q --label "io.morrow-glow.age.sha256=$want" -t "$AGE_IMAGE" "$work/age-build" >/dev/null ||
    die "cannot build $AGE_IMAGE"
  rm -rf "$work/age-unpack" "$work/age-build"
}

# age and age-keygen: no network, no capabilities, read-only root, as the invoking user.
age_docker() {
  docker run --rm -i --network none --cap-drop ALL --security-opt no-new-privileges --read-only \
    --user "$(id -u):$(id -g)" "$@"
}
age_keygen() { age_docker --entrypoint /usr/local/bin/age-keygen "$AGE_IMAGE" "$@"; }
# age_encrypt RECIPIENT: stdin to stdout.
age_encrypt() { age_docker "$AGE_IMAGE" -e -r "$1"; }
# age_decrypt IDENTITY_FILE: stdin to stdout; the identity is mounted read-only.
age_decrypt() { age_docker -v "$1:/run/identity:ro" "$AGE_IMAGE" -d -i /run/identity; }

# read_recipient FILE: print the one age public key in FILE, or fail. Accepts
# the post-quantum hybrid keys (ML-KEM-768 + X25519, age1pq1...) that
# age-keygen 1.4.0 makes by default, and classic X25519 keys (age1...).
read_recipient() {
  [ -f "$1" ] || die "$1: no recipient file (create one with scripts/backup.sh keygen)"
  if grep -q 'AGE-SECRET-KEY-' "$1"; then
    die "$1 holds a private key (identity); give the public key (recipient) file instead"
  fi
  keys=$(grep -v '^[[:space:]]*\(#\|$\)' "$1")
  printf '%s\n' "$keys" | grep -Eqx 'age1pq1[02-9ac-hj-np-z]{1000,}|age1[02-9ac-hj-np-z]{58}' && # Bech32 recipients: post-quantum (long) or X25519 (58 characters)
    [ "$(printf '%s\n' "$keys" | wc -l)" -eq 1 ] ||
    die "$1 must hold exactly one age public key (age1...)"
  printf '%s\n' "$keys"
}

# rclone_conf FILE: an rclone remote "rustfs" for the project's RustFS, mode 0600.
rclone_conf() {
  (
    umask 077
    printf '[rustfs]\ntype = s3\nprovider = Other\nendpoint = http://rustfs:%s\nregion = %s\nforce_path_style = true\naccess_key_id = %s\nsecret_access_key = %s\n' \
      "$MG_RUSTFS_S3_CONTAINER_PORT" "$MG_RUSTFS_REGION" "$(secret MG_RUSTFS_ACCESS_KEY)" "$(secret MG_RUSTFS_SECRET_KEY)" >"$1"
  )
}
# rclone_run CONF DIR ARGS...: rclone on the project's internal network (no
# route out), with DIR at /data, as the invoking user.
rclone_run() {
  conf=$1 data=$2
  shift 2
  docker run --rm --network "${project}_internal" --cap-drop ALL --security-opt no-new-privileges --read-only \
    --tmpfs /tmp --user "$(id -u):$(id -g)" -e HOME=/tmp -e RCLONE_CONFIG=/run/rclone.conf \
    -v "$conf:/run/rclone.conf:ro" -v "$data:/data" "$RCLONE_IMAGE" "$@"
}

# The volume of the model editor (demo/dagster/compose.dagster.yaml).
MODELS_VOLUME=user-models
# models_tool ACCESS ARGS...: a shell command at /models, the volume with what
# people saved in the model editor, as the containers' user, without network.
models_tool() {
  access=$1
  shift
  docker run --rm -i --network none --cap-drop ALL --security-opt no-new-privileges --read-only \
    --user "$MG_DAGSTER_UID:$MG_DAGSTER_GID" -v "${project}_$MODELS_VOLUME:/models:$access" -w /models \
    --entrypoint /bin/sh "$RCLONE_IMAGE" -c "$@"
}
# models_save DIR: all that people saved (SQL, keys, pipelines, what tables mean,
# metrics, charts), into DIR/models; nothing without the volume. Every folder but
# build/, which is made from the others: a kind of file that archive.py (MODEL)
# does not know stops the backup, instead of missing in it.
models_save() {
  docker volume inspect "${project}_$MODELS_VOLUME" >/dev/null 2>&1 || return 0
  mkdir "$1/models"
  models_tool ro 'find . -path ./build -prune -o -type f \( -name "*.sql" -o -name "*.json" \) -print | sort >/dev/shm/names
    [ ! -s /dev/shm/names ] || tar -cf - -T /dev/shm/names' >"$work/models.tar" || return 1
  # Nothing saved yet: tar makes no empty archive.
  [ -s "$work/models.tar" ] || { rm -f "$work/models.tar"; return 0; }
  tar -xf "$work/models.tar" -C "$1/models" --no-same-owner || return 1
  rm -f "$work/models.tar"
}
# models_restore DIR: DIR/models into a new volume; the containers' user owns it.
# nocopy: Docker would give an empty volume the owner of the image's directory again.
models_restore() {
  [ -d "$1/models" ] || return 0
  docker volume create --label "com.docker.compose.project=$project" \
    --label "com.docker.compose.volume=$MODELS_VOLUME" "${project}_$MODELS_VOLUME" >/dev/null || return 1
  docker run --rm --network none --cap-drop ALL --cap-add CHOWN --cap-add FOWNER --security-opt no-new-privileges --read-only \
    -v "${project}_$MODELS_VOLUME:/models:nocopy" --entrypoint /bin/sh "$RCLONE_IMAGE" \
    -c "chown $MG_DAGSTER_UID:$MG_DAGSTER_GID /models && chmod 0700 /models" || return 1
  tar -cf - -C "$1/models" . | models_tool rw,nocopy 'umask 077 && tar -xf - -o'
}

# token PRINCIPAL SECRET_NAME: an OAuth token for a catalog principal, or nothing.
token() {
  printf 'grant_type=client_credentials&client_id=%s&client_secret=%s&scope=PRINCIPAL_ROLE:ALL' "$1" "$(secret "$2")" |
    docker exec -i "$(dc ps -q polaris)" curl -s -m "$HTTP_TIMEOUT_SECONDS" -d @- "http://127.0.0.1:$MG_POLARIS_CATALOG_CONTAINER_PORT/api/catalog/v1/oauth/tokens" |
    python3 -I -c 'import json,sys; print(json.load(sys.stdin).get("access_token", ""))' 2>/dev/null
}
# catalog_in CATALOG TOKEN PATH: GET a catalog API path of CATALOG.
catalog_in() {
  printf 'header = "Authorization: Bearer %s"\n' "$2" |
    docker exec -i "$(dc ps -q polaris)" curl -s -m "$HTTP_TIMEOUT_SECONDS" -K - "http://127.0.0.1:$MG_POLARIS_CATALOG_CONTAINER_PORT/api/catalog/v1/$1$3"
}
# catalog_get TOKEN PATH: GET a catalog API path of the Playground catalog.
catalog_get() { catalog_in "$CATALOG" "$@"; }

# catalogs: "CATALOG PRINCIPAL_PREFIX SECRET_PREFIX" per line, for every catalog
# that Polaris holds: one per environment (ADR-0021), and playground. A
# catalog the bootstrap does not create is an error: its tables could not be
# listed, and a restore would remove their objects. A catalog of the list that
# Polaris lacks (an archive made before it existed) is left out: it has no
# tables yet; the bootstrap creates it after the restore.
catalogs() {
  root=$(token root MG_POLARIS_ROOT_SECRET)
  [ -n "$root" ] || { note "root cannot sign in"; return 1; }
  held=$(printf 'header = "Authorization: Bearer %s"\n' "$root" |
    docker exec -i "$(dc ps -q polaris)" curl -s -m "$HTTP_TIMEOUT_SECONDS" -K - "http://127.0.0.1:$MG_POLARIS_CATALOG_CONTAINER_PORT/api/management/v1/catalogs" |
    python3 -I -c 'import json,sys; print(" ".join(sorted(c["name"] for c in json.load(sys.stdin)["catalogs"])))') ||
    { note "cannot list the catalogs"; return 1; }
  root=
  known=" $(printf '%s' "$MG_ENVIRONMENT_NAMES" | tr , ' ') $CATALOG "
  for catalog in $held; do
    case $known in
      *" $catalog "*) ;;
      *) note "catalog $catalog is not one of the bootstrap's:$known"; return 1 ;;
    esac
    if [ "$catalog" = "$CATALOG" ]; then
      printf '%s mg_ MG_POLARIS_\n' "$catalog"
    else
      printf '%s %s_ MG_POLARIS_%s_\n' "$catalog" "$catalog" "$(printf '%s' "$catalog" | tr '[:lower:]' '[:upper:]')"
    fi
  done
}

# catalog_tables OUT: "CATALOG.NAMESPACE.TABLE METADATA-LOCATION" for every
# table of every catalog, each loaded as that catalog's reader, sorted. Fails
# if a table does not load: a restore removes the objects of tables it does not
# list (archive.py unreferenced), so every catalog must be listed.
catalog_tables() {
  : >"$1"
  catalogs >"$work/catalogs.txt" || return 1
  while read -r catalog principal secret_prefix; do
    reader=$(token "${principal}reader" "${secret_prefix}READER_SECRET")
    [ -n "$reader" ] || { note "${principal}reader cannot sign in"; return 1; }
    namespaces=$(catalog_in "$catalog" "$reader" /namespaces |
      python3 -I -c 'import json,sys; print(" ".join(".".join(n) for n in json.load(sys.stdin)["namespaces"]))') ||
      { note "cannot list the namespaces of catalog $catalog"; return 1; }
    for ns in $namespaces; do
      tables=$(catalog_in "$catalog" "$reader" "/namespaces/$ns/tables" |
        python3 -I -c 'import json,sys; print(" ".join(i["name"] for i in json.load(sys.stdin)["identifiers"]))') ||
        { note "cannot list the tables of $catalog.$ns"; return 1; }
      for t in $tables; do
        location=$(catalog_in "$catalog" "$reader" "/namespaces/$ns/tables/$t" |
          python3 -I -c 'import json,sys; print(json.load(sys.stdin)["metadata-location"])') ||
          { note "$catalog.$ns.$t does not load"; return 1; }
        printf '%s.%s.%s %s\n' "$catalog" "$ns" "$t" "$location" >>"$1"
      done
    done
  done <"$work/catalogs.txt"
  reader=
  sort -o "$1" "$1"
}

# check_restored OBJECTS_DIR: every catalog of the bootstrap exists, each
# writer signs in, every table loads as its catalog's reader, and every table
# of a catalog in $work/archived-catalogs.txt (the archive's) names a metadata
# file that is among the restored objects; a catalog the bootstrap added after
# the restore has only the tables it created. Writes the tables to
# $work/tables.txt.
check_restored() {
  catalog_tables "$work/tables.txt" || return 1
  expected=$(($(printf '%s\n' "$MG_ENVIRONMENT_NAMES" | tr , '\n' | wc -l) + 1)) # the environments and playground
  [ "$(wc -l <"$work/catalogs.txt")" -eq "$expected" ] ||
    { note "the restored catalog lacks one of the bootstrap's $expected catalogs"; return 1; }
  while read -r _catalog principal secret_prefix; do
    [ -n "$(token "${principal}writer" "${secret_prefix}WRITER_SECRET")" ] || { note "${principal}writer cannot sign in"; return 1; }
  done <"$work/catalogs.txt"
  while read -r table location; do
    grep -qx "${table%%.*}" "$work/archived-catalogs.txt" || continue
    case $location in
      s3://*/*) key=${location#s3://} ;;
      *) note "$table: unexpected metadata location $location"; return 1 ;;
    esac
    [ -f "$1/$key" ] || { note "$table: metadata file $location is not among the restored objects"; return 1; }
  done <"$work/tables.txt"
}
