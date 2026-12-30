#!/bin/sh
# End-to-end test of the Bronze ingestion (README.md, "Tests"): a throwaway
# Playground stack and the batches of the small generator configuration with
# change data capture (small-cdc.toml, ADR-0016), delivered in
# two steps (days 1 to 5, then 6 to 9) and loaded incrementally through
# `ingest.py sync` as mg_writer. Two loads are killed in the middle (a crash),
# through a proxy in front of the catalog (tests/catalog_gate.py): one before a
# table commit reaches the catalog, one after the catalog applied a commit whose
# answer never reached the client. The next sync must complete them without
# loading anything twice. The commit record of each load (ADR-0016 decision 7)
# must be written after it, and those that a crash left out filled by the next
# sync. Repeats must load nothing; tampered, changed and
# unauthorized loads must be refused. Then the Bronze tables are checked as
# mg_reader against the landing files and the generator's ground truth, the
# change-event columns of customers and products included.
#
# Needs on the host: docker with compose and python3 3.11+.
# With root, tcpdump and nsenter it also captures the ingest container's
# outbound traffic (telemetry check); without them that part is skipped.
# MG_BUILD_CA_BUNDLE as for deployments/compose/scripts/images.sh.
#
# Prints TAP-style lines; exits 1 if any check fails. Removes the project, its
# volumes, the extra network and all generated files at the end.
set -u
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
compose_dir=$repo/deployments/compose
# The catalog's port, for the gate below (config/defaults.env, ADR-0022).
# shellcheck source=SCRIPTDIR/../../../config/defaults.env
. "$repo/config/defaults.env"
project="mg-ingest-$$"
work=$(mktemp -d)
ingest="$project-ingest"
gate="$project-catalog-gate"
failures=0
tcpdump_pid=

# MG_INGESTION_DIR: the test scripts, for tests/compose.test.yaml.
export COMPOSE_PROJECT_NAME="$project" MG_COMPOSE_SECRETS_DIR="$work/secrets" MG_INGESTION_DIR="$dir"
export MG_LANDING_DIR="$work/landing"

dc() { "$compose_dir/scripts/compose.sh" --progress quiet -f "$dir/compose.ingest.yaml" -f "$dir/tests/compose.test.yaml" \
  -f "$dir/tests/compose.tests-mount.yaml" "$@"; }
ok() { echo "ok - $1"; }
not_ok() { echo "not ok - $1"; failures=$((failures + 1)); }

cleanup() {
  [ -n "$tcpdump_pid" ] && kill "$tcpdump_pid" 2>/dev/null
  docker rm -f -v "$ingest" "$gate" >/dev/null 2>&1 || true
  docker network rm "$project-egress" >/dev/null 2>&1 || true
  dc down -v --remove-orphans >/dev/null 2>&1 || true
  # `down -v` keeps volumes that only services of a profile use (dlt-runs).
  docker volume ls -q --filter "label=com.docker.compose.project=$project" | xargs -r docker volume rm >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT INT TERM

echo "# ingestion test project $project"

# 1. The pipeline image (packages from hashes), and the landing batches from the small configuration
#    with [cdc]: first only days 1 to 5, as if the later days had not arrived yet.
#    Its customers and products are change logs (inserts, updates, deletes); every
#    other table is the same as without [cdc].
if "$compose_dir/scripts/images.sh" pipeline >"$work/build.log" 2>&1; then
  ok "pipeline image built: the ingestion's packages match requirements.txt's hashes"
else
  not_ok "pipeline image built from requirements.txt with hashes"
  sed 's/^/#   /' "$work/build.log"
  exit 1
fi
small="$repo/demo/generator/tests/small-cdc.toml"
# The ingestion configuration for it: the shipped one, with customers and products
# declared change_log (as for demo/generator/generator.toml).
config_rel=bronze.toml
config_in=/opt/morrow-glow/ingestion/$config_rel
python3 "$repo/demo/generator/generate.py" generate --config "$small" --out "$MG_LANDING_DIR" --through-day 5 >/dev/null
chmod -R a+rX "$work"
early=$(python3 "$dir/ingest.py" --config "$dir/$config_rel" batches --landing "$MG_LANDING_DIR" | cut -d' ' -f1)
[ "$(echo "$early" | wc -l)" -eq 5 ] && ok "5 landing batches pass their checks" || not_ok "5 landing batches pass their checks"

# 2. The Playground stack with generated secrets; wait for the bootstrap job.
"$compose_dir/scripts/init-secrets.sh" >/dev/null
start=$(date +%s)
if dc up -d --wait --wait-timeout 240 >"$work/up.log" 2>&1 &&
  [ "$(docker wait "$project-lakehouse-bootstrap-1")" = 0 ]; then
  ok "Playground stack healthy and bootstrapped ($(($(date +%s) - start)) s)"
else
  not_ok "Playground stack healthy and bootstrapped"
  sed 's/^/#   /' "$work/up.log"
  exit 1
fi

# 3. The ingest container idles; each command runs in it with docker exec, so that
#    the capture below sees all of them. Before it starts, the dlt-runs volume
#    for the run reports is given to its user (as scripts/ingest.sh does).
if dc run --rm --no-deps dlt-runs-init >"$work/runs-init.log" 2>&1 &&
  dc run --rm --no-deps dlt-runs-init >>"$work/runs-init.log" 2>&1; then
  ok "dlt-runs volume given to the ingest user (and the job runs again as a no-op)"
else
  not_ok "dlt-runs volume given to the ingest user"
  sed 's/^/#   /' "$work/runs-init.log"
fi
dc run -d --no-deps --name "$ingest" --entrypoint sleep ingest infinity >/dev/null
run_ingest() { docker exec "$ingest" python -s /opt/morrow-glow/ingestion/ingest.py --config "$config_in" "$@"; }
# pyq FILE EXPR: evaluate a Python expression over the JSON document in FILE (as d).
pyq() { python3 -c 'import json, sys; d = json.load(open(sys.argv[1])); print(eval(sys.argv[2]))' "$1" "$2" 2>/dev/null; }

# crash NAME MODE AT ARGS...: a crash in the middle of a real load. ingest.py ARGS runs
# in the ingest container with the catalog behind the gate (tests/catalog_gate.py),
# which trips at table append commit AT, "before" or "after" the catalog applies
# it. As soon as the gate has tripped, the process gets SIGKILL. It runs in the
# same container as the commands after it, so whatever dlt left in its working
# directory is still there for them.
sed "s|^\[catalog\]\$|&\nuri = \"http://catalog-gate:$MG_POLARIS_CATALOG_CONTAINER_PORT/api/catalog\"|" "$dir/$config_rel" |
  docker exec -i "$ingest" sh -c 'cat >/tmp/gate.toml'
crash() {
  name=$1 mode=$2 at=$3
  shift 3
  dc run -d --no-deps --use-aliases --name "$gate" catalog-gate --mode "$mode" --at "$at" >/dev/null
  i=0
  until docker logs "$gate" 2>&1 | grep -q '^listening' || [ $i -ge 100 ]; do i=$((i + 1)); sleep 0.1; done
  docker exec "$ingest" sh -c 'echo $$ >/tmp/crash.pid; exec python -s /opt/morrow-glow/ingestion/ingest.py --config /tmp/gate.toml "$@"' \
    sh "$@" >"$work/$name.out" 2>"$work/$name.err" &
  crash_pid=$!
  i=0
  until docker logs "$gate" 2>&1 | grep -q '^tripped' || [ $i -ge 1800 ]; do i=$((i + 1)); sleep 0.1; done
  docker exec "$ingest" sh -c 'kill -KILL "$(cat /tmp/crash.pid)"' 2>/dev/null
  wait "$crash_pid"
  crash_rc=$?
  docker logs "$gate" >"$work/$name-gate.out" 2>&1
  docker rm -f "$gate" >/dev/null 2>&1
}
# crash_status NAME BATCH: status after a crash. Sets crash_status_rc (0 when no batch
# has a conflict, that is, every table holds all of a batch's rows or none) and
# crash_state, "(state, number of pending tables, gated table pending)" for BATCH.
crash_status() {
  run_ingest status >"$work/$1-status.out" 2>"$work/$1-status.err"
  crash_status_rc=$?
  gated=$(sed -n 's/^tripped [a-z]* commit [0-9]* (\(.*\)): .*/\1/p' "$work/$1-gate.out")
  crash_state=$(pyq "$work/$1-status.out" '[(b["state"], len(b.get("pending_tables", [])), "'"$gated"'" in b.get("pending_tables", [])) for b in d["batches"] if b["batch"] == "'"$2"'"][0]')
}

observe=no
if [ "$(id -u)" = 0 ] && command -v tcpdump >/dev/null && command -v nsenter >/dev/null; then
  # On the internal network a packet to the outside fails before it leaves, so the
  # container also gets a network with a route out, and everything that is not
  # between it and the stack is captured (as in spikes/w3-iceberg-writer/run.sh).
  docker network create "$project-egress" >/dev/null
  docker network connect --gw-priority 1 "$project-egress" "$ingest"
  subnet=$(docker network inspect -f '{{range .IPAM.Config}}{{.Subnet}}{{end}}' "${project}_internal")
  pid=$(docker inspect -f '{{.State.Pid}}' "$ingest")
  nsenter -t "$pid" -n tcpdump -i any -n -U --immediate-mode -w "$work/out.pcap" \
    "not (src net $subnet and dst net $subnet)" >"$work/tcpdump.log" 2>&1 &
  tcpdump_pid=$!
  i=0
  while ! grep -q 'listening on' "$work/tcpdump.log" && [ $i -lt 50 ]; do i=$((i + 1)); sleep 0.1; done
  grep -q 'listening on' "$work/tcpdump.log" && observe=yes
fi

# 4. A crash before a commit: the first load of day 1 is killed while the gate
#    holds back its third table append. Bronze then holds two of day 1's tables,
#    each whole, and the next sync completes day 1 and loads days 2 to 5.
first=$(echo "$early" | head -1)
first_tables=$(pyq "$MG_LANDING_DIR/_manifests/$first.json" 'len(d["files"])')
crash crash-1 before 3 load --batch "$first"
if [ "$crash_rc" = 137 ] && grep -q '^tripped before commit 3 ' "$work/crash-1-gate.out" &&
  [ "$(grep -c '^commit [0-9]* (.*): forwarded, the catalog answered 200$' "$work/crash-1-gate.out")" = 2 ]; then
  ok "a load of day 1 killed while its third table append is held back (2 appends applied)"
else
  not_ok "a load of day 1 killed while its third table append is held back (exit $crash_rc)"
  sed 's/^/#   /' "$work/crash-1-gate.out" "$work/crash-1.err"
fi
crash_status crash-1 "$first"
[ "$crash_state" = "('pending', $((first_tables - 2)), True)" ] && [ "$crash_status_rc" = 0 ] &&
  ok "after the crash: status shows 2 of day 1's $first_tables tables loaded whole, the rest pending, no conflict" ||
  not_ok "after the crash: status shows 2 of day 1's tables loaded, the rest pending (got $crash_state, exit $crash_status_rc)"
gaps_1=$(pyq "$work/crash-1-status.out" 'd["loads_without_commit_record"]')
[ "$(pyq "$work/crash-1-status.out" 'len(d["loads_without_commit_record"])')" = 2 ] &&
  ok "after the crash: status lists the killed load's 2 tables without a commit record" ||
  not_ok "after the crash: status lists the killed load's 2 tables without a commit record (got $gaps_1)"

# 5. Incremental load: sync completes day 1 and loads days 2 to 5; a second sync
#    and a repeated load of one batch load nothing, and Bronze keeps the same snapshots.
run_ingest sync >"$work/sync-1.out" 2>"$work/sync-1.err" &&
  [ "$(pyq "$work/sync-1.out" '" ".join(b["batch"] for b in d["loaded"])')" = "$(echo $early)" ] &&
  ok "sync completes day 1 and loads days 2 to 5, oldest first" ||
  { not_ok "sync completes day 1 and loads days 2 to 5, oldest first"; sed 's/^/#   /' "$work/sync-1.err"; }
[ "$(pyq "$work/sync-1.out" 'd["commit_records_filled"]')" = "$gaps_1" ] &&
  [ "$(pyq "$work/sync-1.out" 'sum(len(b["commit_records"]) == len(b["loaded"]) for b in d["loaded"])')" = 5 ] &&
  ok "sync first fills the 2 commit records that the crash left out, then records each load's tables" ||
  not_ok "sync fills the commit records that the crash left out (got $(pyq "$work/sync-1.out" 'd["commit_records_filled"]'))"
run_ingest status >"$work/status-1.out" 2>"$work/status-1.err" &&
  [ "$(pyq "$work/status-1.out" '" ".join(sorted({b["state"] for b in d["batches"]}))')" = loaded ] &&
  [ "$(pyq "$work/status-1.out" 'd["loads_without_commit_record"]')" = "[]" ] &&
  ok "status: every delivered batch is loaded, and every load has its commit records" ||
  not_ok "status: every delivered batch is loaded, and every load has its commit records"
run_ingest sync >"$work/sync-2.out" 2>"$work/sync-2.err" &&
  [ "$(pyq "$work/sync-2.out" 'len(d["loaded"]), len(d["already_loaded"])')" = "(0, 5)" ] &&
  ok "a second sync loads nothing (5 batches already loaded)" || not_ok "a second sync loads nothing"
third=$(echo "$early" | sed -n 3p)
run_ingest load --batch "$third" >"$work/load-again.out" 2>"$work/load-again.err" &&
  [ "$(pyq "$work/load-again.out" 'd["loaded"], d["load_ids"], len(d["already_loaded"]) > 0')" = "({}, [], True)" ] &&
  ok "loading a loaded batch again loads nothing" || not_ok "loading a loaded batch again loads nothing"
run_ingest status >"$work/status-2.out" 2>"$work/status-2.err"
[ "$(pyq "$work/status-1.out" 'd["tables"]')" = "$(pyq "$work/status-2.out" 'd["tables"]')" ] &&
  ok "Bronze unchanged by the repeats: same row counts and snapshot IDs" || not_ok "Bronze unchanged by the repeats"

# 6. Days 6 to 9 arrive (the late orders of days 1 to 5 among them).
python3 "$repo/demo/generator/generate.py" generate --config "$small" --out "$MG_LANDING_DIR" >/dev/null
chmod -R a+rX "$MG_LANDING_DIR"
batches=$(python3 "$dir/ingest.py" --config "$dir/$config_rel" batches --landing "$MG_LANDING_DIR" | cut -d' ' -f1)
count=$(echo "$batches" | wc -l)
late=$(echo "$batches" | tail -n +6)
sixth=$(echo "$late" | head -1)
[ "$count" -eq 9 ] && ok "9 landing batches pass their checks" || not_ok "9 landing batches pass their checks"

# 7. Refusals before the new batches are loaded: if any loaded anything, the
#    exactly-once checks below would fail.
#    a) A landing file changed after its manifest was written: sync stops there.
cp -a "$MG_LANDING_DIR" "$work/tampered"
sed -i '1s/"USD"/"usd"/' "$work/tampered/orders/$sixth.jsonl"
MG_LANDING_DIR="$work/tampered" dc run --rm --no-deps ingest --config "$config_in" sync >"$work/tampered.out" 2>"$work/tampered.err"
rc=$?
if [ "$rc" = 1 ] && grep -q 'SHA-256 differs' "$work/tampered.err" && [ "$(pyq "$work/tampered.out" 'len(d["loaded"])')" = 0 ]; then
  ok "sync stops at a tampered batch (exit 1) and loads nothing"
else
  not_ok "sync stops at a tampered batch (exit $rc)"
  sed 's/^/#   /' "$work/tampered.err"
fi
#    b) A loaded batch delivered again with other content and a matching manifest.
cp -a "$MG_LANDING_DIR" "$work/changed"
python3 - "$work/changed" "$third" <<'PY'
import hashlib, json, sys
from pathlib import Path
landing, date = Path(sys.argv[1]), sys.argv[2]
path = landing / "orders" / f"{date}.jsonl"
content = path.read_bytes().replace(b'"USD"', b'"usd"', 1)
path.write_bytes(content)
manifest_path = landing / "_manifests" / f"{date}.json"
manifest = json.loads(manifest_path.read_text())
for entry in manifest["files"]:
    if entry["table"] == "orders":
        entry["sha256"] = hashlib.sha256(content).hexdigest()
manifest_path.write_text(json.dumps(manifest))
PY
MG_LANDING_DIR="$work/changed" dc run --rm --no-deps ingest --config "$config_in" load --batch "$third" >"$work/changed.out" 2>"$work/changed.err"
rc=$?
MG_LANDING_DIR="$work/changed" dc run --rm --no-deps ingest --config "$config_in" status >"$work/changed-status.out" 2>"$work/changed-status.err"
rc_status=$?
if [ "$rc" = 1 ] && grep -q 'another version' "$work/changed.err" && [ "$rc_status" = 1 ] &&
  [ "$(pyq "$work/changed-status.out" '[b["state"] for b in d["batches"] if b["batch"] == "'"$third"'"]')" = "['conflict']" ]; then
  ok "a changed file of a loaded batch is a conflict (load exit 1, status exit 1), nothing loaded"
else
  not_ok "a changed file of a loaded batch is a conflict (load exit $rc, status exit $rc_status)"
  sed 's/^/#   /' "$work/changed.err"
fi
#    c) A wrong catalog secret: the catalog refuses the principal; no secret in the output.
docker exec "$ingest" sh -c 'mkdir -p /tmp/bad && cp /run/secrets/rustfs_access_key /run/secrets/rustfs_secret_key /tmp/bad/ &&
  printf wrong-secret > /tmp/bad/polaris_writer_secret' >/dev/null
docker exec -e MG_SECRETS_DIR=/tmp/bad "$ingest" python -s /opt/morrow-glow/ingestion/ingest.py --config "$config_in" sync \
  >"$work/wrong-secret.out" 2>&1
rc=$?
[ "$rc" = 2 ] && ok "a wrong catalog secret stops the sync (exit 2)" || not_ok "a wrong catalog secret stops the sync (exit $rc)"

# 8. A crash after a commit that the client never learned of: a sync of the new
#    days is killed after the catalog applied day 6's second table append and the
#    gate withheld its answer. Bronze holds that table's rows of day 6 (the catalog
#    is the truth), so the next sync must not load them again: the exactly-once
#    checks in step 11 would find them twice.
sixth_tables=$(pyq "$MG_LANDING_DIR/_manifests/$sixth.json" 'len(d["files"])')
crash crash-2 after 2 sync
if [ "$crash_rc" = 137 ] && grep -q '^tripped after commit 2 (.*): the catalog answered 200; answer withheld$' "$work/crash-2-gate.out"; then
  ok "a sync of days 6 to 9 killed after day 6's second table append was applied, its answer withheld"
else
  not_ok "a sync of days 6 to 9 killed after day 6's second table append was applied (exit $crash_rc)"
  sed 's/^/#   /' "$work/crash-2-gate.out" "$work/crash-2.err"
fi
crash_status crash-2 "$sixth"
[ "$crash_state" = "('pending', $((sixth_tables - 2)), False)" ] && [ "$crash_status_rc" = 0 ] &&
  ok "after the crash: status shows the applied append as loaded (2 of day 6's $sixth_tables tables), no conflict" ||
  not_ok "after the crash: status shows 2 of day 6's tables loaded (got $crash_state, exit $crash_status_rc)"
gaps_2=$(pyq "$work/crash-2-status.out" 'd["loads_without_commit_record"]')
[ "$(pyq "$work/crash-2-status.out" 'len(d["loads_without_commit_record"])')" = 2 ] &&
  ok "after the crash: status lists the 2 applied appends of the killed load without a commit record" ||
  not_ok "after the crash: status lists the 2 applied appends without a commit record (got $gaps_2)"

# 9. sync loads exactly the new days.
run_ingest sync >"$work/sync-3.out" 2>"$work/sync-3.err" &&
  [ "$(pyq "$work/sync-3.out" '" ".join(b["batch"] for b in d["loaded"])')" = "$(echo $late)" ] &&
  [ "$(pyq "$work/sync-3.out" 'len(d["already_loaded"])')" = 5 ] &&
  ok "sync loads days 6 to 9 only" || { not_ok "sync loads days 6 to 9 only"; sed 's/^/#   /' "$work/sync-3.err"; }
[ "$(pyq "$work/sync-3.out" 'd["commit_records_filled"]')" = "$gaps_2" ] &&
  ok "sync first fills the 2 commit records that the second crash left out" ||
  not_ok "sync fills the commit records of the second crash (got $(pyq "$work/sync-3.out" 'd["commit_records_filled"]'))"
# 9b. Run reports (ADR-0014): every load that completed left exactly one report
#     directory, named by its load ID, with its tables, rows and dlt's schema; the
#     killed loads and the refused ones left none; nothing half-written remains.
#     scripts/export-runs.sh copies them out of the volume.
if "$dir/scripts/export-runs.sh" "$work/runs" >"$work/export.log" 2>&1; then
  ok "export-runs.sh copies the run reports out of the volume"
else
  not_ok "export-runs.sh copies the run reports out of the volume"
  sed 's/^/#   /' "$work/export.log"
fi
hidden=$(docker exec "$ingest" find /var/lib/mg-dlt-runs -mindepth 1 -name '.*' | wc -l)
if [ "$hidden" = 0 ]; then ok "no half-written run report in the volume"; else not_ok "$hidden half-written run report(s) in the volume"; fi
if python3 - "$work" >"$work/runs-check.out" 2>&1 <<'PY'
import json, sys
from pathlib import Path
work = Path(sys.argv[1])
runs = work / "runs" / "synthetic_retail_bronze"
expected = {}
for name in ("sync-1", "sync-2", "load-again", "sync-3"):
    d = json.loads((work / f"{name}.out").read_text())
    for load in d["loaded"] if "batch" not in d else [d]:
        for load_id in load["load_ids"]:
            expected[load_id] = load
found = sorted(p.name for p in runs.iterdir()) if runs.is_dir() else []
problems = []
if sorted(expected) != found:
    problems.append(f"report directories {found}, load IDs {sorted(expected)}")
for load_id, load in expected.items():
    run = runs / load_id
    r = json.loads((run / "load.json").read_text())
    schema = json.loads((run / r["schema"]["file"]).read_text())
    rows = {f'{r["destination"]["dataset"]}.{t["name"]}': t["rows"] for t in r["tables"]}
    checks = {
        "load ID": r["load_id"] == load_id,
        "batch": r["batch"] == {"date": load["batch"], "manifest_sha256": load["manifest_sha256"]},
        "tables and rows": rows == load["loaded"],
        "named in the summary": load["run_reports"] == [f"synthetic_retail_bronze/{load_id}"],
        "status": r["status"] == "loaded",
        "schema": schema["name"] == r["schema"]["name"] and schema["version_hash"] == r["schema"]["version_hash"],
        "tables in the schema": {t["name"] for t in r["tables"]} <= set(schema["tables"]),
        "only these files": sorted(p.name for p in run.iterdir()) == sorted(["load.json", r["schema"]["file"]]),
    }
    problems += [f"{load_id}: {name}" for name, good in checks.items() if not good]
print(f"{len(expected)} loads checked")
print("\n".join(problems))
sys.exit(1 if problems else 0)
PY
then
  ok "one complete run report per completed load ($(head -1 "$work/runs-check.out")), none for killed or refused loads"
else
  not_ok "one complete run report per completed load"
  sed 's/^/#   /' "$work/runs-check.out"
fi

# 9c. Snapshots in the run reports (ADR-0015 validation item 6): each table's one
#     new snapshot equals the catalog's record of it and follows the snapshot that
#     was current before the load; cross-checked with _dlt_load_id (test only).
docker exec "$ingest" python -s /opt/morrow-glow/ingestion/tests/check_snapshots.py \
  >"$work/snapshots.out" 2>"$work/snapshots.err"
snapshots_rc=$?
grep '^not ok' "$work/snapshots.out" | sed 's/^/#   /' || true
checked=$(grep -c '^ok' "$work/snapshots.out")
bad=$(grep -c '^not ok' "$work/snapshots.out")
if [ "$snapshots_rc" = 0 ] && [ "$bad" = 0 ] && [ "$checked" -gt 1 ]; then
  ok "run reports' snapshots equal the catalog's history ($checked checks; $(grep -m1 '^# ' "$work/snapshots.out" | sed 's/^# //'))"
else
  not_ok "run reports' snapshots equal the catalog's history ($bad failed, exit $snapshots_rc)"
  sed 's/^/#   /' "$work/snapshots.err"
fi

# 9d. Commit records (ADR-0016 decision 7): one per load and table, equal to the
#     catalog's history and to the run reports, those of the killed loads included.
docker exec "$ingest" python -s /opt/morrow-glow/ingestion/tests/check_commits.py \
  >"$work/commits.out" 2>"$work/commits.err"
commits_rc=$?
grep '^not ok' "$work/commits.out" | sed 's/^/#   /' || true
checked=$(grep -c '^ok' "$work/commits.out")
bad=$(grep -c '^not ok' "$work/commits.out")
if [ "$commits_rc" = 0 ] && [ "$bad" = 0 ] && [ "$checked" -gt 1 ]; then
  ok "commit records equal the catalog's history and the run reports ($checked checks; $(grep -m1 '^# ' "$work/commits.out" | sed 's/^# //'))"
else
  not_ok "commit records equal the catalog's history and the run reports ($bad failed, exit $commits_rc)"
  sed 's/^/#   /' "$work/commits.err"
fi

telemetry_off=yes
json_simple=yes
for f in "$work"/sync-*.out "$work/load-again.out"; do
  [ "$(pyq "$f" 'd["telemetry"] == {"dlthub_telemetry": False, "anonymous_tracker_active": False}')" = True ] || telemetry_off=no
  [ "$(pyq "$f" 'd["json_library"]')" = dlt.common.json._simplejson ] || json_simple=no
done
[ "$telemetry_off" = yes ] && ok "dlt telemetry setting false and anonymous tracker inactive in every run" ||
  not_ok "dlt telemetry setting false and anonymous tracker inactive in every run"
[ "$json_simple" = yes ] && ok "dlt serializes with simplejson in every run" || not_ok "dlt serializes with simplejson in every run"
if docker exec "$ingest" python -c 'import orjson' >/dev/null 2>&1; then not_ok "orjson is not installed"; else ok "orjson is not installed"; fi

# 10. A positive control for the capture: a connection attempt to 192.0.2.1
#    (TEST-NET-1, RFC 5737) that must show up.
if [ "$observe" = yes ]; then
  docker exec "$ingest" python -c 'import socket; s = socket.socket(); s.settimeout(2); s.connect_ex(("192.0.2.1", 443))' || true
  sleep 1
  kill -INT "$tcpdump_pid" 2>/dev/null || true
  wait "$tcpdump_pid" 2>/dev/null || true
  tcpdump_pid=
  {
    tcpdump -n -r "$work/out.pcap" -T domain 'udp and dst host 127.0.0.11' 2>/dev/null
    tcpdump -n -r "$work/out.pcap" 'dst port 53 and not dst host 127.0.0.11' 2>/dev/null
  } | sed -n 's/.* [0-9]*[+%]* [A-Z][A-Z0-9]*? \([^ ]*\)\. .*/\1/p' | sort -u >"$work/names.txt"
  tcpdump -n -r "$work/out.pcap" 'tcp[tcpflags] & tcp-syn != 0 and tcp[tcpflags] & tcp-ack == 0 or udp' 2>/dev/null |
    awk '{ for (i = 1; i <= NF; i++) if ($i == ">") { d = $(i + 1); sub(/:$/, "", d); sub(/\.[0-9]+$/, "", d); if (d !~ /^127\./) print d } }' |
    sort -u >"$work/destinations.txt"
  echo "# DNS names looked up: $(tr '\n' ' ' <"$work/names.txt")"
  echo "# outbound destinations outside the stack: $(tr '\n' ' ' <"$work/destinations.txt")"
  if grep -qx polaris "$work/names.txt" && grep -qx rustfs "$work/names.txt" && grep -qx 192.0.2.1 "$work/destinations.txt"; then
    ok "capture saw the lookups of polaris and rustfs and the control connection"
  else
    not_ok "capture saw the lookups of polaris and rustfs and the control connection"
  fi
  others=$(grep -vx 'polaris\|rustfs\|catalog-gate' "$work/names.txt" | tr '\n' ' ' || true)
  [ -z "$others" ] && ok "ingestion looked up no other names (no telemetry)" || not_ok "ingestion looked up other names: $others"
  others=$(grep -vx '192\.0\.2\.1' "$work/destinations.txt" | tr '\n' ' ' || true)
  [ -z "$others" ] && ok "ingestion made no other outbound connection attempts" || not_ok "ingestion tried to reach: $others"
else
  echo "# outbound observation skipped (needs root, tcpdump and nsenter)"
fi

# 11. Bronze as mg_reader: exactly once, equal to the source lines, ground truth,
#    late arrivals and the change-event columns included.
dc run --rm --no-deps bronze-check | tee "$work/check.out"
grep -q '^ok' "$work/check.out" || not_ok "Bronze check ran"
failures=$((failures + $(grep -c '^not ok' "$work/check.out")))

# 12. No secret value in any output or in the stack's logs.
dc logs --no-color >"$work/stack.log" 2>&1
leaks=0
for name in MG_POLARIS_WRITER_SECRET MG_POLARIS_READER_SECRET MG_POLARIS_ROOT_SECRET MG_RUSTFS_ACCESS_KEY MG_RUSTFS_SECRET_KEY \
  MG_POSTGRES_PASSWORD MG_POLARIS_DB_PASSWORD; do
  value=$(sed -n "s/^$name=//p" "$MG_COMPOSE_SECRETS_DIR/compose.env")
  [ -n "$value" ] || continue
  if grep -raqF "$value" "$work"/*.out "$work"/*.err "$work/stack.log" "$work/runs"; then leaks=$((leaks + 1)); fi
done
[ "$leaks" -eq 0 ] && ok "no secret value in the ingestion output, the run reports or the stack's logs" ||
  not_ok "$leaks secret value(s) in output, run reports or logs"

echo "# $failures failure(s)"
[ "$failures" -eq 0 ]
