#!/bin/sh
# End-to-end test of the Dagster assets (README.md, "Tests"): a throwaway
# Playground stack, the batches of the small generator configuration with change
# logs (small-cdc.toml, which the shipped bronze.toml fits) in the landing
# directory, and the pipeline retail_daily (src/mg_dagster/definitions.py):
# the dlt ingestion loads them into Bronze, dbt builds Silver and Gold:
#
#   1. the definitions load with no network at all (`dg check defs`);
#   2. the code location, the daemon and the read-only webserver start
#      (scripts/dagster.sh up); the webserver is published on loopback only;
#      neither it nor the daemon holds a secret or the dbt project;
#   3. the asset graph that the webserver serves equals what dbt's manifest
#      declares: assets (the Bronze tables materialized by the ingestion),
#      dependency edges and one asset check per dbt test; the pipeline and
#      the maintenance job have their schedules, the pipeline's stopped;
#   4. a run launched with scripts/dagster.sh loads every batch into Bronze
#      (its run reports in the dlt-runs volume, shared through its group),
#      materializes every asset, every check passes, and Silver and Gold
#      equal the landing files and the
#      generator's ground truth (demo/dbt/tests/check_silver.py and
#      check_gold.py, read as mg_reader); dbt's files of the run are in the
#      dbt-runs volume, not in the code location's /tmp;
#   5. two runs launched at once wait in the queue and run one after the
#      other, and change no row;
#   6. a fault (Polaris refuses the writer's commits to Gold) fails a run
#      after Silver; once the fault is repaired, the daemon retries only the
#      Gold models, and Gold equals the ground truth again;
#   7. a run whose process dies (the code location's container is killed)
#      is marked failed by run monitoring and retried; Silver and Gold equal
#      the ground truth again;
#   8. a fault that stays: the daemon retries twice, then stops; a run after
#      the repair leaves every row as after the first run;
#   9. the read-only webserver refuses mutations in every request form it
#      parses; its UI loads nothing from another origin;
#  10. the containers look up no name and open no connection outside the
#      stack, and no secret value appears in any output, log or file (the
#      dbt-runs volume included);
#  11. the run history and dbt's run directories survive stopping and
#      starting Dagster's containers;
#  12. scripts/dagster.sh export-runs copies only manifest.json and
#      run_results.json of each run directory; the maintenance job
#      run_history_maintenance and prune-runs keep the newest 50 run
#      directories and leave every other entry alone;
#  13. the SQL editor (after step 4): its unit tests with DuckDB in the
#      pipeline image, then a person's whole path and the refusals
#      (tests/check_editor.py); it holds the read-only keys only, with
#      which no query can write an object to the bucket.
#
# Usage: integration.sh [editor]
#   editor   only what the SQL editor needs: the image, the stack, the first
#            run and step 13 (6 minutes instead of 13, measured 2026-12-30)
#
# Needs on the host: docker with compose, python3 3.11+, curl,
# gzip and sha256sum. With root, tcpdump and nsenter it also captures the
# containers' outbound traffic; with node and Playwright it also opens the UI.
# Without them those parts are skipped. MG_BUILD_CA_BUNDLE as for
# deployments/compose/scripts/images.sh.
#
# Prints TAP-style lines; exits 1 if any check fails. Removes the project, its
# volumes and all generated files at the end.
set -u
only=${1:-}
case $only in '' | editor) ;; *) echo "usage: $0 [editor]" >&2; exit 2 ;; esac
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
compose_dir=$repo/deployments/compose
ingestion=$repo/demo/ingestion
dbt=$repo/demo/dbt
# The containers' users (config/defaults.env, ADR-0022).
# shellcheck source=SCRIPTDIR/../../../config/defaults.env
. "$repo/config/defaults.env"
project="mg-dagster-$$"
work=$(mktemp -d)
failures=0
capture_pids=

export COMPOSE_PROJECT_NAME="$project" MG_COMPOSE_SECRETS_DIR="$work/secrets"
export MG_LANDING_DIR="$work/landing"
# Published on loopback; use ports that do not clash with a running stack.
export MG_RUSTFS_S3_PORT="${MG_TEST_S3_PORT:-19750}" MG_DAGSTER_PORT="${MG_TEST_DAGSTER_PORT:-13050}"
base="http://127.0.0.1:$MG_DAGSTER_PORT"
url="$base/graphql"

dc() {
  "$compose_dir/scripts/compose.sh" --progress quiet -f "$ingestion/compose.ingest.yaml" -f "$dbt/compose.dbt.yaml" \
    -f "$dir/compose.dagster.yaml" -f "$dir/compose.dagster.dev.yaml" "$@"
}
ok() { echo "ok - $1"; }
not_ok() { echo "not ok - $1"; failures=$((failures + 1)); }
show() { sed 's/^/#   /' "$@"; }
# tap FILE: print a helper's TAP lines and count its failures; a helper that
# stopped with an error (a traceback or an "error:" line) counts as one more.
tap() {
  cat "$1"
  failures=$((failures + $(grep -c '^not ok' "$1")))
  if grep -q -e '^Traceback' -e '^error:' "$1"; then not_ok "$(basename "$1"): the checker stopped with an error"; fi
}
assets() { python3 "$dir/tests/check_assets.py" "$@"; }

finish() {
  if [ "$failures" -eq 0 ]; then echo "# all checks passed"; exit 0; else echo "# $failures check(s) failed"; exit 1; fi
}

cleanup() {
  for pid in $capture_pids; do kill "$pid" 2>/dev/null; done
  dc --profile dbt --profile ingest --profile dagster --profile dagster-ui down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "# Dagster test project $project"

# 1. The pipeline image: Dagster, dbt, the ingestion's packages and DuckDB,
#    every file checked against the recorded hashes when it is built.
if "$compose_dir/scripts/images.sh" pipeline >"$work/build.log" 2>&1; then
  ok "pipeline image built: every package matches the recorded hashes"
else
  not_ok "pipeline image built from the recorded hashes"
  show "$work/build.log"
  exit 1
fi

# 2. The definitions load with no network at all: dg validates the Component
#    YAML, dagster-dbt runs `dbt parse`, every definition loads. The copy of
#    the dbt project that dagster-dbt keeps as its state has no profiles.yml.
image=$(sed -n 's/^  image: //p' "$dir/compose.dagster.yaml" | head -1)
docker run --rm --network none --user "$MG_DAGSTER_UID:$MG_DAGSTER_GID" --tmpfs "/tmp:uid=$MG_DAGSTER_UID,gid=$MG_DAGSTER_GID,mode=0700" \
  -e HOME=/tmp -e PYTHONPATH=/opt/morrow-glow/site -e PYTHONDONTWRITEBYTECODE=1 -e DAGSTER_HOME=/tmp/home \
  -e DAGSTER_DG_UPDATE_CHECK_ENABLED=false -e DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false -e DO_NOT_TRACK=1 \
  -e MG_INGESTION_DIR=/opt/morrow-glow/ingestion \
  --entrypoint sh "$image" -c '
    set -e
    mkdir -p /tmp/home /tmp/d/dbt /tmp/p
    printf "telemetry:\n  enabled: false\n" >/tmp/home/dagster.yaml
    cp -R /opt/morrow-glow/dagster/pyproject.toml /opt/morrow-glow/dagster/src /tmp/d/
    cd /opt/morrow-glow/dbt
    cp -R dbt_project.yml catalogs.yml macros models data-tests /tmp/d/dbt/
    sed "s/@MG_[A-Z_]*@/unused/" profiles.yml.in >/tmp/p/profiles.yml
    export DBT_PROFILES_DIR=/tmp/p MG_DBT_PROJECT_DIR=/tmp/d/dbt MG_DBT_EXECUTABLE=/opt/morrow-glow/dagster/scripts/dbt
    export PYTHONPATH=/tmp/d/src:$PYTHONPATH
    cd /tmp/d
    python3 -s -c "import sys; sys.argv[0] = \"dg\"; from dagster_dg_cli.cli import main; main()" check defs
    echo "profiles.yml files in the state: $(find /tmp/d/src -name profiles.yml | wc -l)"' >"$work/check-defs.out" 2>&1
if grep -q "All definitions loaded successfully" "$work/check-defs.out" &&
  grep -q "Finished 'parse' successfully" "$work/check-defs.out" &&
  grep -q "profiles.yml files in the state: 0" "$work/check-defs.out"; then
  ok "dg check defs passes with no network; dagster-dbt's copy of the dbt project has no profiles.yml"
else
  not_ok "dg check defs passes with no network"
  show "$work/check-defs.out"
fi

# 3. Landing batches of the small configuration with change logs (every day), the stack with
#    generated secrets and Dagster's services. Bronze stays empty: the pipeline loads it.
python3 "$repo/demo/generator/generate.py" generate --config "$repo/demo/generator/tests/small-cdc.toml" \
  --out "$MG_LANDING_DIR" >/dev/null
chmod -R a+rX "$work"
"$compose_dir/scripts/init-secrets.sh" >/dev/null
start=$(date +%s)
if dc up -d --wait --wait-timeout 240 >"$work/up.log" 2>&1 && dc wait lakehouse-bootstrap >>"$work/up.log" 2>&1 &&
  "$dir/scripts/dagster.sh" up >>"$work/up.log" 2>&1; then
  ok "Playground stack, then the code location, the daemon and the read-only webserver (scripts/dagster.sh up) start ($(($(date +%s) - start)) s)"
else
  not_ok "Playground stack, code location, daemon and read-only webserver start"
  show "$work/up.log"
  dc logs dagster-code dagster-daemon dagster-webserver 2>&1 | tail -40 | show
  exit 1
fi

# 4. Where the webserver listens and what it holds.
published=$(dc port dagster-webserver 3000 2>&1 | sort -u | tr '\n' ' ')
if [ "$published" = "127.0.0.1:$MG_DAGSTER_PORT " ]; then
  ok "the webserver is published on 127.0.0.1:$MG_DAGSTER_PORT only"
else
  not_ok "the webserver is published on loopback only (published: $published)"
fi
if dc exec -T dagster-webserver sh -c '[ "$(ls -A /run/secrets)" = dagster_db_password ] && [ ! -e /opt/morrow-glow/dbt ] &&
  [ ! -e /opt/morrow-glow/dagster/src ] && [ ! -e /var/lib/mg-dbt-runs ]' &&
  dc exec -T dagster-code test -r /run/secrets/polaris_writer_secret; then
  ok "the webserver has only the instance storage password, no dbt project, no definitions and no dbt run directories; only the code location has the writer's secret"
else
  not_ok "the webserver has only the instance storage password, no dbt project, no definitions and no dbt run directories"
fi
daemon=$(dc ps -q dagster-daemon)
if dc exec -T dagster-daemon sh -c '[ "$(ls -A /run/secrets)" = dagster_db_password ] && [ ! -e /opt/morrow-glow/dbt ] &&
  [ ! -e /opt/morrow-glow/dagster/src ] && [ ! -e /var/lib/mg-dbt-runs ]' &&
  [ "$(docker inspect -f '{{range $name, $net := .NetworkSettings.Networks}}{{$name}} {{end}}' "$daemon")" = "${project}_internal " ] &&
  [ -z "$(docker inspect -f '{{range $port, $bindings := .NetworkSettings.Ports}}{{if $bindings}}{{$port}}{{end}}{{end}}' "$daemon")" ]; then
  ok "the daemon has only the instance storage password, no dbt project, no definitions and no dbt run directories, is on the internal network only and publishes no port"
else
  not_ok "the daemon has only the instance storage password, no dbt project, no definitions and no dbt run directories, is on the internal network only and publishes no port"
fi
mode=$(dc exec -T dagster-code stat -c %u:%g:%a /var/lib/mg-dbt-runs 2>&1)
if [ "$mode" = "$MG_DAGSTER_UID:$MG_DAGSTER_GID:750" ]; then
  ok "the code location's dbt-runs volume belongs to its user, mode 0750 (group read for the Control Plane)"
else
  not_ok "the code location's dbt-runs volume belongs to its user, mode 0750 (group read for the Control Plane) (found: $mode)"
fi

# Outbound traffic of the code location and the webserver from here on, of
# the daemon from its last start in step 8 and of the code location again
# after its restart in step 9 (start-ups are not observed; step 2 shows the
# code location's start-up step needs no network).
observe=no
if [ "$(id -u)" = 0 ] && command -v tcpdump >/dev/null && command -v nsenter >/dev/null; then
  subnet=$(docker network inspect "${project}_internal" -f '{{range .IPAM.Config}}{{.Subnet}}{{end}}')
  observe=yes
fi
# capture SERVICE: record the service's packets into a new file (a stopped
# container's network namespace goes away: capture again after a restart).
captures=0
capture() {
  [ "$observe" = yes ] || return 0
  captures=$((captures + 1))
  pid=$(docker inspect -f '{{.State.Pid}}' "$(dc ps -q "$1")")
  # Everything but traffic within the stack network and the published port.
  nsenter -t "$pid" -n tcpdump -i any -n -U --immediate-mode -w "$work/$1.$captures.pcap" \
    "not (src net $subnet and dst net $subnet) and not tcp port 3000" >"$work/$1.$captures.tcpdump.log" 2>&1 &
  capture_pids="$capture_pids $!"
  i=0
  while ! grep -q 'listening on' "$work/$1.$captures.tcpdump.log" && [ $i -lt 50 ]; do i=$((i + 1)); sleep 0.1; done
  grep -q 'listening on' "$work/$1.$captures.tcpdump.log" || observe=no
}
capture dagster-code
capture dagster-webserver

# 5. The asset graph that the webserver serves, against dbt's manifest.
state=/tmp/dagster/src/mg_dagster/defs/.local_defs_state/DbtProjectComponent__dbt__/project
dc exec -T dagster-code cat "$state/target/manifest.json" >"$work/manifest.json"
assets graph "$url" "$work/graph.json" >"$work/graph.err" 2>&1 || show "$work/graph.err"
assets compare "$work/manifest.json" "$work/graph.json" >"$work/compare.out" 2>&1
tap "$work/compare.out"
assets schedules "$url" >"$work/schedules.out" 2>&1
tap "$work/schedules.out"

# 6. A run of every asset, launched from the code location's container.
first_run=none
first_dir=none
tmp_kb() { dc exec -T dagster-code du -sk /tmp | cut -f1; }
tmp_before=$(tmp_kb)
if run_id=$("$dir/scripts/dagster.sh" launch 2>"$work/launch-1.err"); then
  first_run=$run_id
  assets wait "$url" "$run_id" 600 >"$work/run-1.status"
  assets run "$url" "$run_id" >"$work/run-1.out" 2>&1
  tap "$work/run-1.out"
else
  not_ok "scripts/dagster.sh launch submits a run"
  show "$work/launch-1.err"
fi

# dagster-dbt names the run's target directory <op>-<run id[:7]>-<random[:7]>
# under DBT_TARGET_PATH: in the dbt-runs volume, not in /tmp (ADR-0014,
# decision 6). /tmp grew by 5.5 MB a run before.
prefix=$(printf %.7s "$first_run")
in_tmp=$(dc exec -T dagster-code find /tmp -name "*-$prefix-*" 2>&1)
tmp_growth=$(($(tmp_kb) - tmp_before))
if [ -z "$in_tmp" ] && [ "$tmp_growth" -lt 1024 ]; then
  ok "the run left no dbt directory in the code location's /tmp ($tmp_growth KB more in /tmp)"
else
  not_ok "the run left no dbt directory in the code location's /tmp ($tmp_growth KB more; found: $in_tmp)"
fi
first_dir=$(dc exec -T dagster-code find /var/lib/mg-dbt-runs -mindepth 1 -maxdepth 1 -type d -name "*-$prefix-*" -printf '%f\n' 2>&1)
if [ "$(printf '%s\n' "$first_dir" | grep -c .)" -eq 1 ] &&
  dc exec -T dagster-code test -f "/var/lib/mg-dbt-runs/$first_dir/manifest.json" &&
  dc exec -T dagster-code test -f "/var/lib/mg-dbt-runs/$first_dir/run_results.json"; then
  ok "the run's dbt directory $first_dir is in the dbt-runs volume, with manifest.json and run_results.json"
else
  not_ok "the run's dbt directory is in the dbt-runs volume, with manifest.json and run_results.json (found: $first_dir)"
  first_dir=none
fi
# scripts/dbt_runs.py recognizes the name that dagster-dbt gave it.
"$dir/scripts/dagster.sh" prune-runs --dry-run >"$work/prune-1.json" 2>&1
if python3 -I - "$work/prune-1.json" <<'EOF'; then
import json, sys
r = json.load(open(sys.argv[1]))
# The dbt docs site (scripts/dbt_docs.py), and its next one while it is made.
r["ignored"] = [n for n in r["ignored"] if n.split(".")[0] != "docs"]
assert r == {"kept": 1, "removed": [], "ignored": [], "dry_run": True}, r
EOF
  ok "scripts/dagster.sh prune-runs --dry-run counts the run's directory and nothing else"
else
  not_ok "scripts/dagster.sh prune-runs --dry-run counts the run's directory and nothing else"
  show "$work/prune-1.json"
fi

# Bronze, through the ingestion's own status (as mg_writer): the run loaded every
# batch. Its run reports are in the dlt-runs volume, which the code location
# shares with the ingest container through the volume's group (2770, setgid).
if dc run --rm --no-deps ingest status >"$work/bronze-status.json" 2>"$work/bronze-status.err" &&
  python3 -I - "$work/bronze-status.json" <<'EOF'; then
import json, sys
r = json.load(open(sys.argv[1]))
assert len(r["batches"]) == 9 and all(b["state"] == "loaded" for b in r["batches"]), r["batches"]
assert not r["unknown_source_files"], r
EOF
  ok "Bronze: the run loaded all 9 batches (ingest.py status)"
else
  not_ok "Bronze: the run loaded all 9 batches (ingest.py status)"
  show "$work/bronze-status.json" "$work/bronze-status.err"
fi
dlt_runs=$(dc exec -T dagster-code sh -c 'stat -c %a:%g /var/lib/mg-dlt-runs; find /var/lib/mg-dlt-runs -mindepth 2 -maxdepth 2 -type d ! -name ".*" | wc -l' 2>&1 | tr '\n' ' ')
case $dlt_runs in
  "2770:$MG_INGEST_GID "[1-9]*) ok "the run wrote its dlt run reports to the dlt-runs volume (mode:group, count: $dlt_runs)" ;;
  *) not_ok "the run wrote its dlt run reports to the dlt-runs volume, mode 2770, group $MG_INGEST_GID (found: $dlt_runs)" ;;
esac

# Silver and Gold, read as mg_reader, against the landing files and the ground truth.
reader() { dc run --rm --no-deps dbt-reader "$@"; }
dump() { reader show --output json --limit 1000000 --inline "$(python3 "$dbt/tests/check_$1.py" dump-sql)" >"$2" 2>&1; }
for layer in silver gold; do
  if dump "$layer" "$work/$layer.dump"; then
    python3 "$dbt/tests/check_$layer.py" check --landing "$MG_LANDING_DIR" --dump "$work/$layer.dump" --truth \
      >"$work/$layer.check" 2>&1
    tap "$work/$layer.check"
  else
    not_ok "mg_reader dumps the $layer tables"
    show "$work/$layer.dump"
  fi
done

# same_rows A B: two dumps hold the same JSON result (dbt's log lines around it carry timings).
same_rows() { grep -q '^\[' "$1" && [ "$(grep '^\[' "$1")" = "$(grep '^\[' "$2")" ]; }
# unchanged NAME: dump Silver and Gold again; both equal the first run's rows.
unchanged() {
  dump silver "$work/$1-silver.dump"
  dump gold "$work/$1-gold.dump"
  same_rows "$work/silver.dump" "$work/$1-silver.dump" && same_rows "$work/gold.dump" "$work/$1-gold.dump"
}

# 6b. The SQL editor (ADR-0024). It is started here: it needs the tables of
#     the first run, and only this step uses it.
if docker run --rm --network none --tmpfs /tmp -v "$repo/demo/dbt:/w/demo/dbt:ro" -v "$repo/config:/w/config:ro" \
  -e PYTHONPATH=/opt/morrow-glow/site -e PYTHONDONTWRITEBYTECODE=1 --entrypoint python3 "$image" \
  -s -m unittest /w/demo/dbt/tests/test_editor.py /w/demo/dbt/tests/test_metrics.py \
  /w/demo/dbt/tests/test_own_metrics.py >"$work/editor-unit.log" 2>&1 && ! grep -q skipped "$work/editor-unit.log"; then
  ok "the editor's unit tests pass with the image's dbt, MetricFlow and DuckDB ($(sed -n 's/^Ran \([0-9]* tests\).*/\1/p' "$work/editor-unit.log"))"
else
  not_ok "the editor's unit tests pass with the image's dbt, MetricFlow and DuckDB, none skipped"
  show "$work/editor-unit.log"
fi
dc --profile dagster up -d --wait --wait-timeout 120 model-editor >"$work/editor-up.log" 2>&1 || show "$work/editor-up.log"
keys=$(dc exec -T model-editor ls -A /run/secrets 2>&1 | sort | tr '\n' ' ')
if [ "$keys" = "polaris_reader_secret rustfs_reader_access_key rustfs_reader_secret_key " ]; then
  ok "the editor holds the keys of the catalog's reader and the storage's reader only"
else
  not_ok "the editor holds the keys of the catalog's reader and the storage's reader only (found: $keys)"
fi
# The bucket's objects, listed with the pipeline's key: the editor's may not list.
objects() {
  dc exec -T dagster-code python3 -s - <<'EOF'
import sys

sys.path.insert(0, "/opt/morrow-glow/dbt/scripts")
import duckdb
import render_config

shared, secret = render_config.shared_defaults(), render_config.secret
con = duckdb.connect(config={"extension_directory": "/opt/morrow-glow/duckdb-extensions"})
con.execute("LOAD httpfs")
con.execute(
    f"CREATE SECRET (TYPE s3, KEY_ID '{secret('rustfs_access_key')}', SECRET '{secret('rustfs_secret_key')}', "
    f"ENDPOINT 'rustfs:{shared['MG_RUSTFS_S3_CONTAINER_PORT']}', URL_STYLE 'path', USE_SSL false, "
    f"REGION '{shared['MG_RUSTFS_REGION']}')"
)
print(*con.execute("SELECT count(*), md5(string_agg(file, ',' ORDER BY file)) FROM glob('s3://warehouse/**')").fetchone())
EOF
}
before=$(objects 2>"$work/objects.err")
dc exec -T model-editor python3 -I - writes <"$dir/tests/check_editor.py" >"$work/editor-writes.out" 2>&1
tap "$work/editor-writes.out"
after=$(objects 2>>"$work/objects.err")
if [ "${before%% *}" -gt 0 ] && [ "$before" = "$after" ]; then
  ok "the queries that try to write leave the bucket's ${before%% *} objects as they were"
else
  not_ok "the queries that try to write leave the bucket's objects as they were (before: $before, after: $after)"
  show "$work/editor-writes.out" "$work/objects.err"
fi
dc exec -T model-editor python3 -I - <"$dir/tests/check_editor.py" >"$work/editor.out" 2>&1
tap "$work/editor.out"
if unchanged editor; then
  ok "after the editor's checks every Silver and Gold row of the project is as after the first run"
else
  not_ok "after the editor's checks every Silver and Gold row of the project is as after the first run"
fi
[ "$only" != editor ] || finish

# 7. Two runs launched at once, with nothing new in Bronze: the queue
#    (instance/dagster.yaml, max_concurrent_runs 1) runs them one after the
#    other, and they change no row.
if run_a=$("$dir/scripts/dagster.sh" launch 2>"$work/launch-2.err") &&
  run_b=$("$dir/scripts/dagster.sh" launch 2>>"$work/launch-2.err") &&
  assets wait "$url" "$run_a" 600 >/dev/null && assets wait "$url" "$run_b" 600 >/dev/null; then
  assets queue "$url" "$run_a" "$run_b" >"$work/queue.out" 2>&1
  tap "$work/queue.out"
  if unchanged queue; then
    ok "after both runs every Silver and Gold row is as after the first run"
  else
    not_ok "after both runs every Silver and Gold row is as after the first run"
  fi
else
  not_ok "two runs launched at once are submitted and end"
  show "$work/launch-2.err"
fi

# 8. A failure and its retry. The fault: the writer's two write privileges
#    move from the whole catalog to the namespace silver, so Polaris refuses
#    its commits to Gold. The daemon is stopped while the run fails and the
#    fault is repaired; started again, it finds the failure it missed and
#    retries the run against the repaired catalog.
polaris=$(dc ps -q polaris)
# grant_call METHOD JSON: add (PUT) or revoke (POST) a grant of the writer
# catalog role as root; prints the HTTP code. Token and body go through a
# curl config on stdin, so they are in no command line.
grant_call() {
  {
    printf 'header = "Authorization: Bearer %s"\nheader = "Content-Type: application/json"\n' "$token"
    printf 'data = "%s"\n' "$(printf '%s' "$2" | sed 's/["\\]/\\&/g')"
  } | docker exec -i "$polaris" curl -s -m 10 -K - -X "$1" -o /dev/null -w '%{http_code} ' \
    "http://127.0.0.1:$MG_POLARIS_CATALOG_CONTAINER_PORT/api/management/v1/catalogs/playground/catalog-roles/writer/grants"
}
# writer_grants fault | repair: prints the four HTTP codes (201 each).
writer_grants() {
  token=$(printf 'grant_type=client_credentials&client_id=root&client_secret=%s&scope=PRINCIPAL_ROLE:ALL' \
    "$(sed -n 's/^MG_POLARIS_ROOT_SECRET=//p' "$MG_COMPOSE_SECRETS_DIR/compose.env")" |
    docker exec -i "$polaris" curl -s -m 10 -d @- "http://127.0.0.1:$MG_POLARIS_CATALOG_CONTAINER_PORT/api/catalog/v1/oauth/tokens" |
    sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p')
  for privilege in TABLE_WRITE_DATA TABLE_WRITE_PROPERTIES; do
    catalog="{\"grant\":{\"type\":\"catalog\",\"privilege\":\"$privilege\"}}"
    silver="{\"grant\":{\"type\":\"namespace\",\"namespace\":[\"silver\"],\"privilege\":\"$privilege\"}}"
    if [ "$1" = fault ]; then
      grant_call PUT "$silver" && grant_call POST "$catalog"
    else
      grant_call PUT "$catalog" && grant_call POST "$silver"
    fi
  done
  token=
}
grants_ok() { [ "$1" = "201 201 201 201 " ]; }
daemon_up() { dc up -d --no-deps --wait --wait-timeout 120 dagster-daemon >>"$work/daemon.log" 2>&1; }

codes=$(writer_grants fault)
if grants_ok "$codes"; then
  ok "the fault: the writer's write privileges now cover the namespace silver only (HTTP $codes)"
else
  not_ok "the fault is set up (HTTP $codes)"
fi
dc stop dagster-daemon >"$work/daemon.log" 2>&1
failed_run=
if failed_run=$("$dir/scripts/dagster.sh" launch 2>"$work/launch-3.err") &&
  assets wait "$url" "$failed_run" 10 STARTING STARTED SUCCESS FAILURE CANCELED | grep -q '"status": "QUEUED"'; then
  ok "with the daemon stopped, a launched run waits in the queue"
else
  not_ok "with the daemon stopped, a launched run waits in the queue"
  show "$work/launch-3.err"
fi
# The daemon starts the run; once it has started, the daemon is stopped again.
daemon_up && assets wait "$url" "$failed_run" 60 STARTED SUCCESS FAILURE CANCELED >/dev/null
dc stop dagster-daemon >>"$work/daemon.log" 2>&1
assets wait "$url" "$failed_run" 600 >/dev/null
assets failed "$url" "$failed_run" >"$work/failed.out" 2>&1
tap "$work/failed.out"
if unchanged failed; then
  ok "after the failed run every Silver and Gold row is as after the first run"
else
  not_ok "after the failed run every Silver and Gold row is as after the first run"
fi
codes=$(writer_grants repair)
if grants_ok "$codes" && daemon_up; then
  ok "the repair: the writer's write privileges cover the catalog again (HTTP $codes); the daemon is started"
else
  not_ok "the fault is repaired and the daemon started (HTTP $codes)"
  show "$work/daemon.log"
fi
assets retry "$url" "$failed_run" 300 >"$work/retry.out" 2>&1
tap "$work/retry.out"
if dump gold "$work/retry-gold.dump"; then
  python3 "$dbt/tests/check_gold.py" check --landing "$MG_LANDING_DIR" --dump "$work/retry-gold.dump" --truth \
    >"$work/retry-gold.check" 2>&1
  tap "$work/retry-gold.check"
else
  not_ok "mg_reader dumps the gold tables after the retry"
fi
capture dagster-daemon

# 9. A run whose process dies. The code location's container is killed while
#    a run is in the middle of dbt build; the run stays STARTED, holding the
#    queue's only slot, until run monitoring (instance/dagster.yaml) marks it
#    failed after its maximum runtime, here shortened to 40 s with the tag
#    dagster/max_runtime. The daemon then retries it like any other failed run.
killed_run=$(python3 -I -c 'import uuid; print(uuid.uuid4())')
if dc exec -T dagster-code /opt/morrow-glow/dagster/scripts/with-db-password.sh python3 -s -m dagster job launch --job retail_daily \
  --workspace /opt/morrow-glow/dagster/workspace.yaml --run-id "$killed_run" \
  --tags '{"dagster/retry_strategy": "FROM_ASSET_FAILURE", "dagster/max_runtime": "40"}' >"$work/launch-killed.log" 2>&1 &&
  assets progress "$url" "$killed_run" 120 2 | grep -q '"status": "STARTED"' &&
  dc kill dagster-code >"$work/kill.log" 2>&1 &&
  assets wait "$url" "$killed_run" 0 | grep -q '"status": "STARTED"'; then
  ok "the code location's container is killed during a run, after two models; the run still shows STARTED"
else
  not_ok "the code location's container is killed during a run; the run still shows STARTED"
  show "$work/launch-killed.log" "$work/kill.log"
fi
if dc up -d --no-deps --wait --wait-timeout 300 dagster-code >>"$work/kill.log" 2>&1; then
  capture dagster-code
else
  not_ok "the code location starts again after it was killed"
  show "$work/kill.log"
fi
assets killed "$url" "$killed_run" 300 40 >"$work/killed.out" 2>&1
tap "$work/killed.out"
assets retry "$url" "$killed_run" 300 >"$work/resumed.out" 2>&1
tap "$work/resumed.out"
for layer in silver gold; do
  if dump "$layer" "$work/resumed-$layer.dump"; then
    python3 "$dbt/tests/check_$layer.py" check --landing "$MG_LANDING_DIR" --dump "$work/resumed-$layer.dump" --truth \
      >"$work/resumed-$layer.check" 2>&1
    tap "$work/resumed-$layer.check"
  else
    not_ok "mg_reader dumps the $layer tables after the killed run's retry"
  fi
done

# 10. A fault that stays: the daemon retries twice (run_retries.max_retries),
#    each retry fails, and then it stops. After the repair, a new run
#    materializes everything, every check passes, and no row has changed.
fault_codes=$(writer_grants fault)
if stuck_run=$("$dir/scripts/dagster.sh" launch 2>"$work/launch-4.err"); then
  assets exhausted "$url" "$stuck_run" 2 600 20 >"$work/exhausted.out" 2>&1
  tap "$work/exhausted.out"
else
  not_ok "a run with the fault in place is submitted"
  show "$work/launch-4.err"
fi
codes=$(writer_grants repair)
if grants_ok "$fault_codes" && grants_ok "$codes" &&
  run_id=$("$dir/scripts/dagster.sh" launch 2>"$work/launch-5.err") &&
  assets wait "$url" "$run_id" 600 | grep -q '"status": "SUCCESS"'; then
  assets run "$url" "$run_id" >"$work/run-5.out" 2>&1
  tap "$work/run-5.out"
  if unchanged final; then
    ok "after the failures and retries, a new run leaves every Silver and Gold row as after the first run"
  else
    not_ok "after the failures and retries, a new run leaves every Silver and Gold row as after the first run"
  fi
else
  not_ok "after the fault (HTTP $fault_codes) and its repair (HTTP $codes) a new run succeeds"
  show "$work/launch-5.err"
fi

# 11. The read-only webserver accepts no mutation; its UI loads nothing from elsewhere.
assets mutations "$url" >"$work/mutations.out" 2>&1
tap "$work/mutations.out"
if command -v node >/dev/null && node -e "require('playwright')" >/dev/null 2>&1; then
  if (cd "$work" && node "$dir/tests/ui_hosts.mjs" "$base" "$work/ui.png") >"$work/ui.out" 2>&1 &&
    [ "$(cat "$work/ui.out")" = "{\"origins\":[\"$base\"],\"rendered\":true}" ]; then
    ok "the UI draws the asset graph in a browser and requests nothing from another origin"
  else
    not_ok "the UI draws the asset graph and requests nothing from another origin"
    show "$work/ui.out"
  fi
else
  echo "# UI check skipped (needs node and Playwright)"
fi

# 12. Outbound traffic of the three containers.
if [ "$observe" = yes ]; then
  sleep 2
  for pid in $capture_pids; do kill -INT "$pid" 2>/dev/null; wait "$pid" 2>/dev/null; done
  capture_pids=
  for service in dagster-code dagster-webserver dagster-daemon; do
    for pcap in "$work/$service".*.pcap; do
      tcpdump -n -r "$pcap" -T domain 'udp and dst host 127.0.0.11' 2>/dev/null
    done | grep -o -E '(A|AAAA)\? [^ ]+' | sed 's/^.*? //; s/\.$//' | sort -u >"$work/$service.names"
    echo "# DNS names looked up by $service: $(tr '\n' ' ' <"$work/$service.names")"
    for pcap in "$work/$service".*.pcap; do
      tcpdump -n -r "$pcap" 'tcp[tcpflags] & tcp-syn != 0 and tcp[tcpflags] & tcp-ack == 0 and not dst net 127.0.0.0/8' \
        2>/dev/null
    done >"$work/$service.syn"
  done
  if [ "$(grep -cvxE 'polaris|rustfs|postgres|dagster-code' "$work/dagster-code.names")" = 0 ] &&
    grep -qx polaris "$work/dagster-code.names" &&
    [ "$(grep -cvxE 'dagster-code|postgres' "$work/dagster-webserver.names")" = 0 ] &&
    [ "$(grep -cvxE 'dagster-code|postgres' "$work/dagster-daemon.names")" = 0 ]; then
    ok "the code location looks up only polaris, rustfs, postgres and itself; the webserver and the daemon only the code location and postgres"
  else
    not_ok "the containers look up only names within the stack"
  fi
  if [ ! -s "$work/dagster-code.syn" ] && [ ! -s "$work/dagster-webserver.syn" ] && [ ! -s "$work/dagster-daemon.syn" ]; then
    ok "no container opens a connection outside the stack network: no telemetry, no update check"
  else
    not_ok "no container opens a connection outside the stack network"
    show "$work/dagster-code.syn" "$work/dagster-webserver.syn" "$work/dagster-daemon.syn"
  fi
else
  echo "# outbound observation skipped (needs root, tcpdump and nsenter)"
fi

# 13. No secret value in any output, the logs of every container of the stack
#     (Dagster's three included), the code location's files (dbt's target/
#     and logs, dagster-dbt's state), the instance's storage (the dagster
#     database: runs, event logs), its files (compute logs) or dbt's run directories (the dbt-runs volume:
#     manifests, run results, dbt's logs, compiled SQL).
dc --profile dbt --profile ingest --profile dagster --profile dagster-ui logs --no-color >"$work/stack.log" 2>&1
# The search reads the Dagster containers' logs: proof the log holds them.
for service in dagster-code dagster-daemon dagster-webserver; do
  grep -q "^$service-1 " "$work/stack.log" || not_ok "the stack log holds $service's log (the leak search cannot be trusted)"
done
# /tmp is a tmpfs, which docker cp cannot read: tar it from inside.
mkdir "$work/code-files"
dc exec -T dagster-code tar -C /tmp -cf - dagster profile 2>/dev/null | tar -C "$work/code-files" -xf -
code_files=$(find "$work/code-files/dagster" -type f | wc -l)
docker run --rm --network none --user "$MG_DAGSTER_UID:$MG_DAGSTER_GID" -v "${project}_dagster-data:/data:ro" --entrypoint tar "$image" \
  -C /data -cf - . 2>/dev/null | (mkdir "$work/instance" && tar -C "$work/instance" -xf -)
instance_files=$(find "$work/instance" -type f | wc -l)
# The instance storage, as plain SQL (the Unix socket: peer authentication).
dc exec -T postgres pg_dump -U postgres --no-owner dagster >"$work/instance-db.sql" 2>"$work/instance-db.err" || true
if grep -q '^COPY public.event_logs ' "$work/instance-db.sql" && [ "$(grep -c '^COPY public.runs ' "$work/instance-db.sql")" = 1 ]; then
  ok "the instance storage dump holds Dagster's runs and event logs ($(wc -c <"$work/instance-db.sql") bytes)"
else
  not_ok "the instance storage dump holds Dagster's runs and event logs (the leak search cannot be trusted)"
  show "$work/instance-db.err"
fi
docker run --rm --network none --user "$MG_DAGSTER_UID:$MG_DAGSTER_GID" -v "${project}_dbt-runs:/data:ro" --entrypoint tar "$image" \
  -C /data -cf - . 2>/dev/null | (mkdir "$work/dbt-runs" && tar -C "$work/dbt-runs" -xf -)
dbt_run_files=$(find "$work/dbt-runs" -type f | wc -l)
# The profile written from the secret files must hold them: proof the search works.
if grep -qF "$(sed -n 's/^MG_POLARIS_WRITER_SECRET=//p' "$MG_COMPOSE_SECRETS_DIR/compose.env")" \
  "$work/code-files/profile/profiles.yml"; then
  rm -rf "$work/code-files/profile"
else
  not_ok "the code location's profiles.yml holds the writer's secret (the leak search cannot be trusted)"
fi
leaks=0
for name in MG_POSTGRES_PASSWORD MG_RUSTFS_ACCESS_KEY MG_RUSTFS_SECRET_KEY MG_RUSTFS_READER_ACCESS_KEY MG_RUSTFS_READER_SECRET_KEY MG_POLARIS_DB_PASSWORD MG_DAGSTER_DB_PASSWORD \
  MG_POLARIS_ROOT_SECRET MG_POLARIS_WRITER_SECRET MG_POLARIS_READER_SECRET; do
  value=$(sed -n "s/^$name=//p" "$MG_COMPOSE_SECRETS_DIR/compose.env")
  [ -n "$value" ] || { not_ok "secret $name was generated"; continue; }
  if grep -raqF "$value" "$work"/*.out "$work"/*.err "$work"/*.json "$work"/*.dump "$work"/*.sql "$work/stack.log" \
    "$work/code-files" "$work/instance" "$work/dbt-runs" 2>/dev/null; then
    leaks=$((leaks + 1))
  fi
done
if [ "$leaks" -eq 0 ] && [ "$instance_files" -gt 0 ] && [ "$code_files" -gt 0 ] && [ "$dbt_run_files" -gt 0 ]; then
  ok "no secret value in any output, log, the code location's $code_files files outside its profile, the instance's database and its $instance_files files or the $dbt_run_files files of dbt's run directories"
else
  not_ok "$leaks secret value(s) in output, logs or files (files read: code location $code_files, instance $instance_files, dbt runs $dbt_run_files)"
fi

# 14. The run history is in the dagster-data volume and dbt's run directories
#     in the dbt-runs volume: both survive stopping and starting Dagster's
#     containers (scripts/dagster.sh stop, up).
if "$dir/scripts/dagster.sh" stop >"$work/restart.log" 2>&1 && "$dir/scripts/dagster.sh" up >>"$work/restart.log" 2>&1 &&
  assets wait "$url" "$first_run" 5 | grep -q '"status": "SUCCESS"' &&
  assets wait "$url" "$stuck_run" 5 | grep -q '"status": "FAILURE"' &&
  assets run "$url" "$run_id" >"$work/after-restart.out" 2>&1; then
  ok "after scripts/dagster.sh stop and up, the webserver still shows the first, the failed and the last run, the latest materializations and checks"
else
  not_ok "the run history survives stopping and starting Dagster's containers"
  show "$work/restart.log" "$work/after-restart.out" 2>/dev/null
fi
if [ "$first_dir" != none ] && dc exec -T dagster-code test -f "/var/lib/mg-dbt-runs/$first_dir/run_results.json"; then
  ok "the first run's dbt directory is still in the dbt-runs volume after stop and up"
else
  not_ok "the first run's dbt directory is still in the dbt-runs volume after stop and up"
fi

# 15. dbt's run directories: export and retention (scripts/dagster.sh).
# volume CMD: a shell command in the code location's container, in the volume.
volume() { dc exec -T dagster-code sh -c "cd /var/lib/mg-dbt-runs && $1"; }
real_dirs=$(volume 'ls -1' | grep -v '^docs' | sort)
real_count=$(printf '%s\n' "$real_dirs" | grep -c .)
# Export: exactly the two files the extractor reads, of every run directory
# that has them, byte for byte, and nothing else (no other file, no empty
# directory for a run directory that has neither).
volume 'find . -mindepth 2 -maxdepth 2 -type f \( -name manifest.json -o -name run_results.json \) | sort | xargs sha256sum' \
  >"$work/volume-files.sha256" 2>&1
sed 's/^[0-9a-f]*  //' "$work/volume-files.sha256" >"$work/volume-files.list"
without=$(printf '%s\n' "$real_dirs" | while read -r d; do grep -q "^\./$d/" "$work/volume-files.list" || echo "$d"; done)
echo "# run directories with neither manifest.json nor run_results.json: ${without:-none}"
if "$dir/scripts/dagster.sh" export-runs "$work/exported" >"$work/export.log" 2>&1 &&
  (cd "$work/exported" && find . -mindepth 1 \( -type f -o -type d -empty -o ! -type d \) | sort) >"$work/exported.list" &&
  diff "$work/volume-files.list" "$work/exported.list" >>"$work/export.log" 2>&1 &&
  (cd "$work/exported" && sha256sum -c --quiet "$work/volume-files.sha256") >>"$work/export.log" 2>&1; then
  ok "scripts/dagster.sh export-runs copies the $(wc -l <"$work/volume-files.list") manifest.json and run_results.json files of the $real_count run directories, byte for byte, and nothing else"
else
  not_ok "scripts/dagster.sh export-runs copies manifest.json and run_results.json of every run directory and nothing else"
  show "$work/export.log"
fi
if "$dir/scripts/dagster.sh" export-runs "$work/exported" >"$work/export-again.log" 2>&1; then
  not_ok "scripts/dagster.sh export-runs refuses a directory that is not empty"
else
  ok "scripts/dagster.sh export-runs refuses a directory that is not empty (exit $?)"
fi
# Retention: 55 older run directories, and entries that are not run
# directories (a file, another directory, a link with a run directory's name).
# shellcheck disable=SC2016 # expanded by the container's shell
volume 'i=0; while [ $i -lt 55 ]; do
    d=$(printf "old_run-%07x-%07x" $i $i); mkdir "$d" && echo "{}" >"$d/manifest.json" &&
    touch -d "$(printf "2020-01-01 00:00:%02d" $i)" "$d"; i=$((i + 1)); done &&
  echo note >notes.txt && mkdir keep-me && ln -s /tmp link_run-0000000-0000000' >"$work/fake.log" 2>&1
prune_check() {
  python3 -I - "$@" <<'EOF'
import json, sys
path, kept, removed_prefix, removed_count, dry_run = sys.argv[1:6]
r = json.load(open(path))
assert r["kept"] == int(kept), r["kept"]
assert len(r["removed"]) == int(removed_count), r["removed"]
assert all(n.startswith(removed_prefix) for n in r["removed"]), r["removed"]
ignored = [n for n in r["ignored"] if n.split(".")[0] != "docs"]
assert ignored == ["keep-me", "link_run-0000000-0000000", "notes.txt"], r["ignored"]
assert r["dry_run"] is (dry_run == "true"), r["dry_run"]
EOF
}
run_dirs() {
  volume "find . -mindepth 1 -maxdepth 1 -type d -regextype posix-extended -regex './[A-Za-z0-9_]+-[0-9a-f]{7}-[0-9a-f]{7}' | wc -l"
}
# The maintenance job (run here from the command line, as its daily schedule
# does) keeps the newest 50: the real ones and the newest fakes stay; the
# oldest fakes go.
over=$((real_count + 55 - 50))
pruned=
if run_id=$("$dir/scripts/dagster.sh" maintain 2>"$work/launch-6.err") &&
  assets wait "$url" "$run_id" 300 | grep -q '"status": "SUCCESS"'; then
  [ "$(run_dirs)" -eq 50 ] && pruned=1
fi
left_old=$(volume "ls -1d old_run-* 2>/dev/null | wc -l")
if [ -n "$pruned" ] && [ "$left_old" -eq $((55 - over)) ]; then
  ok "run_history_maintenance kept the newest 50 run directories: removed the $over oldest, all of them old"
else
  not_ok "run_history_maintenance kept the newest 50 run directories ($(run_dirs) left, $left_old old)"
  show "$work/fake.log" "$work/launch-6.err"
fi
after=$(volume 'ls -1' | sort)
missing=$(printf '%s\n' "$real_dirs" | while read -r d; do printf '%s\n' "$after" | grep -qxF -- "$d" || echo "$d"; done)
if [ -z "$missing" ] && volume 'test -f notes.txt && test -d keep-me && test -L link_run-0000000-0000000' &&
  dc exec -T dagster-code test -d /tmp/dagster; then
  ok "every real run directory, the file, the other directory, the link and the link's target are still there"
else
  not_ok "every real run directory and every other entry is still there (missing: $missing)"
fi
# prune-runs: one more old run directory makes 51; --dry-run removes
# nothing, then the old one goes.
volume 'd=old_run-fffffff-fffffff; mkdir "$d" && echo "{}" >"$d/manifest.json" && touch -d "2020-01-02 00:00:00" "$d"' >>"$work/fake.log" 2>&1
if "$dir/scripts/dagster.sh" prune-runs --dry-run >"$work/prune-dry.json" 2>&1 &&
  prune_check "$work/prune-dry.json" 50 old_run- 1 true 2>"$work/prune-check.err" &&
  [ "$(run_dirs)" -eq 51 ] &&
  "$dir/scripts/dagster.sh" prune-runs >"$work/prune.json" 2>&1 &&
  prune_check "$work/prune.json" 50 old_run- 1 false 2>>"$work/prune-check.err" &&
  [ "$(run_dirs)" -eq 50 ]; then
  ok "scripts/dagster.sh prune-runs: --dry-run removes nothing, then the oldest run directory over 50 is removed"
else
  not_ok "scripts/dagster.sh prune-runs keeps the newest 50 run directories ($(run_dirs) left)"
  show "$work/prune-dry.json" "$work/prune.json" "$work/prune-check.err" 2>/dev/null
fi

finish
