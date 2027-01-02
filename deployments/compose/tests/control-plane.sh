#!/bin/sh
# End-to-end test of the Control Plane on the Playground (roadmap re-plan
# 2026-12-24, A1): it reads the pipeline's own run volumes while the pipeline
# runs, in a throwaway Compose project.
#
#   deployments/compose/tests/control-plane.sh
#
# 1. builds the image; starts the Playground, the Dagster services and the
#    Control Plane, which finds no run yet;
# 2. lists the pipelines with their schedules; runs the retail daily
#    load (dlt into Bronze, dbt, every test) from the command line;
# 3. without restarting it, the Control Plane shows that dlt load and that dbt
#    run (Overview, catalog and lineage, ontology check);
# 4. starts a second run through the Control Plane's runs API (A4), twice with
#    one idempotency key, and sees one run succeed; reads its log (events and
#    raw output, whole and from each cursor on); starts and cancels a third
#    and reads its log; cancels runs late in their start, which must write
#    nothing; finds each in the audit log; the published Dagster webserver
#    refuses to start runs and the internal one publishes no port;
# 5. checks its container: non-root, read-only root file system, no
#    capabilities, the run volumes read-only, the port on 127.0.0.1 only;
#    every route but the health check refuses a request without the token.
# Needs Docker and 5 to 40 minutes: it builds the project's images
# (scripts/images.sh, every package checked against recorded hashes; a few
# seconds once Docker has them cached). MG_BUILD_CA_BUNDLE as for
# scripts/images.sh.
set -u
compose_dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$compose_dir/../.." && pwd)
dagster=$repo/demo/dagster
dbt=$repo/demo/dbt
ingestion=$repo/demo/ingestion
project="mg-cp-$$"
work=$(mktemp -d)
failures=0

export COMPOSE_PROJECT_NAME="$project" MG_COMPOSE_SECRETS_DIR="$work/secrets"
export MG_LANDING_DIR="$work/landing"
export MG_RUSTFS_S3_PORT="${MG_TEST_S3_PORT:-19751}" MG_DAGSTER_PORT="${MG_TEST_DAGSTER_PORT:-13051}"
export MG_CONTROL_PLANE_PORT="${MG_TEST_CONTROL_PLANE_PORT:-18091}" MG_WEB_PORT="${MG_TEST_WEB_PORT:-18001}"
api="http://127.0.0.1:$MG_CONTROL_PLANE_PORT/api/v1"

dc() {
  "$compose_dir/scripts/compose.sh" --progress quiet -f "$ingestion/compose.ingest.yaml" -f "$dbt/compose.dbt.yaml" \
    -f "$dagster/compose.dagster.yaml" -f "$dagster/compose.dagster.dev.yaml" \
    -f "$compose_dir/compose.control-plane.yaml" -f "$compose_dir/compose.control-plane.dev.yaml" "$@"
}
ok() { echo "ok - $1"; }
not_ok() { echo "not ok - $1"; failures=$((failures + 1)); }
show() { sed 's/^/#   /' "$@"; }
# The token goes to curl in a header file, never in its argument list.
get() { curl -sf --max-time 30 -H "@$work/auth" "$api/$1"; }
# json PATH EXPR: evaluates EXPR on the answer of GET PATH (python, d = answer).
json() { get "$1" | python3 -I -c "import json,sys; d=json.load(sys.stdin); print($2)"; }

cleanup() {
  dc --profile dbt --profile ingest --profile dagster --profile dagster-ui --profile control-plane down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "# Control Plane test project $project"

python3 "$repo/demo/generator/generate.py" generate --config "$repo/demo/generator/tests/small-cdc.toml" \
  --out "$MG_LANDING_DIR" >/dev/null
chmod -R a+rX "$work"
"$compose_dir/scripts/init-secrets.sh" >/dev/null
(umask 077 && printf 'Authorization: Bearer %s\n' "$("$compose_dir/scripts/control-plane.sh" token)" >"$work/auth")

start=$(date +%s)
if "$compose_dir/scripts/images.sh" >"$work/build.log" 2>&1; then
  ok "images built ($(($(date +%s) - start)) s)"
else
  not_ok "images built"; show "$work/build.log"; exit 1
fi
if dc up -d --wait --wait-timeout 240 >"$work/up.log" 2>&1 && dc wait lakehouse-bootstrap >>"$work/up.log" 2>&1 &&
  "$dagster/scripts/dagster.sh" up >>"$work/up.log" 2>&1 &&
  dc run --rm --no-deps dlt-runs-init >>"$work/up.log" 2>&1 &&
  "$compose_dir/scripts/control-plane.sh" up >>"$work/up.log" 2>&1; then
  ok "Playground, Dagster, the Control Plane and the web UI start; both are healthy"
else
  not_ok "Playground, Dagster and the Control Plane start"; show "$work/up.log"
  dc logs control-plane 2>&1 | tail -20 | show; exit 1
fi
# The product's configuration (without the developers' override files)
# publishes one port, the web UI's, on loopback.
# compose.sh adds compose.dev.yaml; ask Docker Compose directly for the files alone.
published=$(docker compose --project-directory "$compose_dir" --env-file "$compose_dir/../../config/defaults.env" --env-file "$MG_COMPOSE_SECRETS_DIR/compose.env" \
  -f "$compose_dir/compose.yaml" -f "$ingestion/compose.ingest.yaml" -f "$dagster/compose.dagster.yaml" \
  -f "$compose_dir/compose.control-plane.yaml" --profile dagster --profile control-plane --profile dagster-ui \
  config --format json 2>&1 |
  python3 -I -c 'import json,sys; s=json.load(sys.stdin)["services"]; print(sorted((n, p.get("host_ip"), p.get("target")) for n, v in s.items() for p in v.get("ports", [])))' 2>&1)
[ "$published" = "[('web', '127.0.0.1', 8000)]" ] &&
  ok "without the developers' override files only the web UI publishes a port, on 127.0.0.1" ||
  not_ok "only the web UI publishes a port (found: $published)"
web="http://127.0.0.1:$MG_WEB_PORT"
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$web/up")
[ "$code" = 200 ] && ok "the web UI answers on 127.0.0.1" || not_ok "the web UI answers on 127.0.0.1 (got $code)"
where=$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' --max-time 10 "$web/")
case $where in
  "302 $web/sign-in" | "303 $web/sign-in") ok "a page without a session goes to the sign-in" ;;
  *) not_ok "a page without a session goes to the sign-in (got $where)" ;;
esac
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 -H 'Host: attacker.example' "$web/sign-in")
[ "$code" = 400 ] && ok "the web UI refuses another Host (DNS rebinding)" || not_ok "another Host refused (got $code)"
runs=$(json overview 'd["dbt"]["runs"]' 2>&1)
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$api/overview")
[ "$code" = 401 ] && ok "without the token the API answers 401" || not_ok "without the token the API answers 401 (got $code)"
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$api/health")
[ "$code" = 200 ] && ok "the health check needs no token" || not_ok "the health check needs no token (got $code)"
[ "$runs" = 0 ] && ok "before any run the Overview shows no dbt run" || not_ok "no dbt run before any run (found: $runs)"

# The dbt docs site (ADR-0031), made before the code location was healthy.
if get "dbt-docs?file=index.html" >"$work/docs.html" && get "dbt-docs?file=config.js" >"$work/docs.js" &&
  get "dbt-docs?file=info_schema/v1/dbt.models.parquet" | head -c 4 | grep -q PAR1 &&
  ! grep -q __DBT_DOCS__ "$work/docs.html" && grep -q '"duckdb_cdn_base": *"/build/dbt-docs.js?"' "$work/docs.js" &&
  grep -q '"telemetry": *{"enabled": *false' "$work/docs.js"; then
  ok "the dbt docs are there before any run, with the web UI's DuckDB and no telemetry"
else
  not_ok "the dbt docs are there before any run"; show "$work/docs.js"
fi

schedules=$(json pipelines "[(p['name'], p['schedule']['cron'], p['schedule']['running'], p['schedule']['next_run_at'] is not None) for p in d['pipelines']]" 2>&1)
[ "$schedules" = "[('retail_daily', '0 6 * * *', False, False), ('run_history_maintenance', '30 5 * * *', True, True)]" ] &&
  ok "the pipelines API lists both pipelines, the load's schedule stopped and the maintenance's running" ||
  not_ok "the pipelines API lists both schedules (found: $schedules)"

run_status() { # run id → status, from the read-only webserver's GraphQL API
  curl -sf --max-time 10 -H 'Content-Type: application/json' \
    --data "{\"query\":\"{ runOrError(runId: \\\"$1\\\") { ... on Run { status } } }\"}" \
    "http://127.0.0.1:$MG_DAGSTER_PORT/graphql" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["data"]["runOrError"].get("status"))'
}
wait_run() { # run id, seconds
  i=0
  while [ "$i" -lt "$2" ]; do
    s=$(run_status "$1" 2>/dev/null)
    case "$s" in SUCCESS | FAILURE | CANCELED) echo "$s"; return ;; esac
    sleep 5; i=$((i + 5))
  done
  echo timeout
}
overview_after() { # run number
  runs=$(json overview 'd["dbt"]["runs"]' 2>&1)
  outcome=$(json overview 'd["dbt"]["last_run"]["attributes"]["outcome"]' 2>&1)
  [ "$runs" -ge "$1" ] 2>/dev/null && [ "$outcome" = success ] &&
    ok "after run $1 the Overview shows $runs dbt runs, the newest a success, without a restart" ||
    not_ok "after run $1 the Overview shows the new dbt run (runs $runs, outcome $outcome)"
}
post() { # path, JSON body → status code; the body in $work/post.json
  curl -s -o "$work/post.json" -w '%{http_code}' --max-time 30 -H "@$work/auth" \
    -H 'Content-Type: application/json' --data "$2" "$api/$1"
}
field() { python3 -I -c "import json,sys; print(json.load(open(sys.argv[1]))$1)" "$work/post.json"; }
# logs RUN_ID MODE: reads the run's log through the runs API and prints one
# line. MODE "pages" also reads the events again 7 at a time after each
# cursor and compares, and reads every captured file's output twice: whole,
# and from each answer's cursor on (no line lost, none repeated).
logs() {
  python3 -I - "$api" "$work/auth" "$1" "$2" <<'PY'
import json, sys, urllib.parse, urllib.request
api, auth, run, mode = sys.argv[1:]
header = open(auth).read().strip().split(": ", 1)
def get(path, **params):
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    req = urllib.request.Request(f"{api}/runs/{run}/{path}?{query}", headers={header[0]: header[1]})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)
def events(limit):
    out, after = [], None
    while True:
        page = get("events", after=after, limit=limit)
        out += page["events"]; after = page["cursor"]
        if not page["has_more"]:
            return out, page["status"]
def output(file):
    page = get("output", file=file)
    return page["stdout"] + page["stderr"]
whole, status = events(500)
kinds = {e["kind"] for e in whole}
files = sorted({e["file"] for e in whole if e["file"]})
raw = {f: output(f) for f in files}
text = "".join(raw.values())
escapes = any(c in text + "".join(e["message"] for e in whole) for c in "\r\x07") or "\x1b]" in text
result = {"status": status, "events": len(whole), "files": len(files), "escapes": escapes,
          "dlt": '"loaded"' in text, "dbt": "fct_order_items" in text,
          "kinds": sorted(k for k in kinds if k in ("run_start", "step_start", "asset_materialization", "run_success", "run_canceled", "run_canceling"))}
if mode == "pages":
    paged, _ = events(7)
    result["paged_same"] = [json.dumps(e, sort_keys=True) for e in paged] == [json.dumps(e, sort_keys=True) for e in whole]
    stepped = {f: "" for f in files}
    for f in files:
        cursor = None
        while True:
            page = get("output", file=f, cursor=cursor)
            chunk = page["stdout"] + page["stderr"]
            if not chunk or page["cursor"] == cursor:
                break
            stepped[f] += chunk; cursor = page["cursor"]
    result["output_same"] = all(stepped[f] == raw[f] for f in files)
print(json.dumps(result, sort_keys=True))
PY
}

# Run 1 from the command line, as before the runs API.
if run_id=$("$dagster/scripts/dagster.sh" launch 2>"$work/launch-1.err"); then
  status=$(wait_run "$run_id" 900)
  [ "$status" = SUCCESS ] && ok "Dagster run 1 (command line) succeeded" || not_ok "Dagster run 1 succeeded (status $status)"
else
  not_ok "Dagster run 1 launched"; show "$work/launch-1.err"
fi
overview_after 1
batch=$(json overview 'd["dlt"]["last_load"]["attributes"]["batch"]["date"]' 2>&1)
[ -n "$batch" ] && [ "$batch" != None ] && ok "run 1 loaded Bronze with dlt; the load shows up without a restart (last batch $batch)" ||
  not_ok "run 1's dlt load shows up without a restart (found: $batch)"

# Run 2 through the Control Plane's runs API, twice with the same key.
key="e2e-$project"
code=$(post runs "{\"idempotency_key\":\"$key\"}")
run_id=$(field '["id"]' 2>/dev/null)
[ "$code" = 201 ] && ok "the runs API started run 2 (201, ${run_id%%-*})" || { not_ok "the runs API started run 2 (got $code)"; show "$work/post.json"; }
code=$(post runs "{\"idempotency_key\":\"$key\"}")
again=$(field '["id"]' 2>/dev/null)
[ "$code" = 200 ] && [ -n "$run_id" ] && [ "$again" = "$run_id" ] && ok "the same idempotency key answers the same run (200)" ||
  not_ok "the same idempotency key answers the same run (got $code, ${again:-none})"
i=0; status=
while [ "$i" -lt 900 ]; do
  status=$(json "runs/$run_id" 'd["status"]' 2>/dev/null)
  case "$status" in success | failure | canceled) break ;; esac
  sleep 5; i=$((i + 5))
done
[ "$status" = success ] && ok "run 2 succeeded, as the runs API reports it" || not_ok "run 2 succeeded (status ${status:-none})"
by=$(json runs "[(r['pipeline']['title'], r['trigger'], r['launched_by']) for r in d['runs'] if r['id'] == '$run_id']" 2>&1)
[ "$by" = "[('Retail daily load', 'manual', 'local')]" ] && ok "the run list names run 2's pipeline, trigger and who started it" ||
  not_ok "the run list names run 2's pipeline, trigger and starter (found: $by)"
first=$(json runs "sorted(r['trigger'] for r in d['runs'] if r['retry_of'] is None)[0]" 2>&1)
[ "$first" = command_line ] && ok "run 1 shows the command line as its trigger" || not_ok "run 1's trigger (found: $first)"
overview_after 2
log=$(logs "$run_id" pages 2>&1)
check() { python3 -I -c "import json,sys; d=json.loads(sys.argv[1]); sys.exit(0 if ($1) else 1)" "$log" 2>/dev/null; }
check 'd["events"] > 20 and {"run_start", "step_start", "asset_materialization", "run_success"} <= set(d["kinds"])' &&
  ok "run 2's events are in the runs API: run start, steps, materializations, success" || not_ok "run 2's events (found: $log)"
check 'd["files"] >= 1 and d["dlt"] and d["dbt"]' &&
  ok "run 2's raw output holds dlt's load summary and dbt's model lines" || not_ok "run 2's raw output (found: $log)"
check 'd["paged_same"] and d["output_same"]' &&
  ok "read again from each cursor, the events and the output have no gap and no repeat" || not_ok "reading from cursors (found: $log)"
check 'not d["escapes"]' && ok "the log text has no control sequence but colours" || not_ok "control sequences removed (found: $log)"

# Run 3 is canceled while it waits in the queue or runs.
code=$(post runs '{}')
run_id=$(field '["id"]' 2>/dev/null)
code=$(post "runs/$run_id/cancel" '{}')
[ "$code" = 202 ] && ok "stopping run 3 was accepted (202)" || { not_ok "stopping run 3 was accepted (got $code)"; show "$work/post.json"; }
i=0
while [ "$i" -lt 300 ]; do
  status=$(json "runs/$run_id" 'd["status"]' 2>/dev/null)
  case "$status" in canceled | success | failure) break ;; esac
  sleep 2; i=$((i + 2))
done
[ "$status" = canceled ] && ok "run 3 is canceled" || not_ok "run 3 is canceled (status ${status:-none})"
log=$(logs "$run_id" whole 2>&1)
check 'd["status"] == "canceled" and "run_canceled" in d["kinds"]' &&
  ok "the canceled run's log is readable and ends with its cancellation" || not_ok "the canceled run's log (found: $log)"
# A run is `starting` for some 6.5 s (measured 2026-12-30), and Dagster refuses to
# stop it then: the Control Plane asks until it can. Near the end of the start a run
# that is only marked as canceled does all its work.
for late in 4 5 6; do # seconds after `starting`
  code=$(post runs '{"model":"gold.dim_store"}')
  run_id=$(field '["id"]' 2>/dev/null)
  i=0
  while [ "$i" -lt 300 ] && [ "$(json "runs/$run_id" 'd["status"]' 2>/dev/null)" = queued ]; do
    sleep 0.2; i=$((i + 1))
  done
  sleep "$late"
  post "runs/$run_id/cancel" '{}' >/dev/null
  answer=$(field '["status"]' 2>/dev/null)
  i=0; status=
  while [ "$i" -lt 60 ]; do
    status=$(json "runs/$run_id" 'd["status"]' 2>/dev/null)
    case "$status" in canceled | success | failure) break ;; esac
    sleep 1; i=$((i + 1))
  done
  sleep 10 # a run that was only marked would write its table by now
  end=$(json "runs/$run_id" 'd["status"], d["materializations"]' 2>&1)
  [ "$answer" = canceling ] && [ "$end" = "canceled 0" ] &&
    ok "a run canceled $late s into its start stays canceled and writes nothing" ||
    not_ok "a run canceled $late s into its start (launch $code, answer ${answer:-none}, end $end)"
done
# An own Silver table from Bronze and an own pipeline (ADR-0026).
send() { # method, path, file with a JSON body or - for none → status code; the body in $work/post.json
  if [ "$3" = - ]; then set -- "$1" "$2"; else set -- "$1" "$2" -H 'Content-Type: application/json' --data "@$3"; fi
  method=$1 path=$2
  shift 2
  curl -s -o "$work/post.json" -w '%{http_code}' --max-time 120 -X "$method" -H "@$work/auth" "$@" "$api/$path"
}
finished() { # run id → status, materializations
  i=0
  while [ "$i" -lt 300 ]; do
    case $(json "runs/$1" 'd["status"]' 2>/dev/null) in canceled | success | failure) break ;; esac
    sleep 2; i=$((i + 2))
  done
  json "runs/$1" 'd["status"], d["materializations"], d["pipeline"]["name"]' 2>&1
}
echo '{"table":"bronze.raw_orders"}' >"$work/draft.json"
code=$(send POST models/draft "$work/draft.json")
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print(json.dumps({"sql": d["sql"], "key": d["key"]}))' "$work/post.json" >"$work/model.json" 2>/dev/null
code="$code $(send PUT models/silver/my_orders "$work/model.json")"
check=$(field '["check"]["warnings"]' 2>/dev/null)
[ "$code $check" = "200 200 []" ] && ok "a drafted Silver table is saved with its key, without a warning" ||
  { not_ok "a drafted Silver table is saved with its key (got $code, warnings ${check:-none})"; show "$work/post.json"; }
# The Parquet files are compressed: DuckDB reads the names of the models.
models="import duckdb; print(duckdb.sql(\"select name from '/var/lib/mg-dbt-runs/docs/info_schema/v1/dbt.models.parquet'\"))"
documented=no
for _ in $(seq 30); do
  if dc exec -T dagster-code python3 -s -c "$models" 2>/dev/null | grep -qw silver__my_orders; then documented=yes; break; fi
  sleep 2
done
[ "$documented" = yes ] && ok "the dbt docs have the new table" || not_ok "the dbt docs have the new table after 60 s"
echo '{"sql":"select * from bronze.raw_orders","key":["order_id"]}' >"$work/twice.json"
code=$(send PUT models/silver/twice "$work/twice.json")
[ "$code $(field '["code"]' 2>/dev/null)" = "422 key_not_unique" ] && ok "a key with several rows is refused" ||
  { not_ok "a key with several rows is refused (got $code)"; show "$work/post.json"; }
bronze=$(json tables 'sum(t["schema"] == "bronze" for t in d["tables"])')
for load in false true; do
  echo "{\"tables\":[\"silver.my_orders\"],\"include_upstream\":true,\"load_new_data\":$load}" >"$work/pipeline.json"
  code=$(send PUT pipelines/mine "$work/pipeline.json")
  code="$code $(post runs '{"pipeline":"mine"}')"
  want=1
  [ "$load" = false ] || want=$((bronze + 1))
  end=$(finished "$(field '["id"]' 2>/dev/null)")
  [ "$code: $end" = "200 201: success $want mine" ] && ok "an own pipeline builds its $want tables and no other (new data: $load)" ||
    not_ok "an own pipeline builds its $want tables (new data: $load; got $code: $end)"
done
echo '{"sql":"select order_id, customer_id, status from silver.my_orders except all select order_id, customer_id, status from silver.orders"}' >"$work/compare.json"
code=$(send POST query "$work/compare.json")
[ "$code $(field '["rows"]' 2>/dev/null)" = "200 []" ] && ok "the own table has the rows of the project's" ||
  { not_ok "the own table has the rows of the project's (got $code)"; show "$work/post.json"; }
listed=$(json 'runs?pipeline=mine' 'len(d["runs"])' 2>&1)
code="$(send DELETE models/silver/my_orders -) $(send DELETE pipelines/mine -) $(send DELETE models/silver/my_orders -)"
[ "$listed: $code" = "2: 422 200 200" ] && ok "a table that a pipeline names is deleted only after the pipeline" ||
  not_ok "a pipeline's runs and the deletion of its table (runs $listed, $code)"
dc logs control-plane 2>&1 | grep -c '"audit":"run\.' >"$work/audits" || true
[ "$(cat "$work/audits")" -ge 4 ] && ok "every start and cancel is in the audit log ($(cat "$work/audits") lines)" ||
  not_ok "every start and cancel is in the audit log (found $(cat "$work/audits"))"

# Only the internal webserver accepts mutations, and it has no published port.
refused=$(curl -s --max-time 10 -H 'Content-Type: application/json' \
  --data '{"query":"mutation { launchRun(executionParams: {selector: {repositoryLocationName: \"demo\", repositoryName: \"__repository__\", jobName: \"retail_daily\"}}) { __typename } }"}' \
  "http://127.0.0.1:$MG_DAGSTER_PORT/graphql")
case "$refused" in
  *LaunchRunSuccess*) not_ok "the published webserver refuses to start runs" ;;
  *) ok "the published webserver refuses to start runs" ;;
esac
ops=$(dc ps -q dagster-webserver-ops)
ports=$(docker inspect -f '{{range $p, $b := .NetworkSettings.Ports}}{{range $b}}{{.HostIp}}:{{.HostPort}} {{end}}{{end}}' "$ops")
[ -z "$ports" ] && ok "the internal webserver publishes no port" || not_ok "the internal webserver publishes no port (found: $ports)"
nets=$(docker inspect -f '{{range $n, $v := .NetworkSettings.Networks}}{{$n}} {{end}}' "$ops")
case "$nets" in *published*) not_ok "the internal webserver is not on the published network ($nets)" ;;
  *) ok "the internal webserver is on internal networks only ($nets)" ;; esac
tables=$(json catalog 'len(d["tables"])' 2>&1)
[ "$tables" -gt 10 ] 2>/dev/null && ok "the catalog lists the run's $tables tables" || not_ok "the catalog lists the run's tables (found: $tables)"
edges=$(json catalog 'len(d["edges"])' 2>&1)
[ "$edges" -gt 10 ] 2>/dev/null && ok "the lineage has $edges edges" || not_ok "the lineage has edges (found: $edges)"
found=$(json ontology 'd["catalog_check"]["tables"]["found"]' 2>&1)
[ "$found" = 7 ] && ok "the ontology's 7 table mappings are found in the live run" || not_ok "ontology mappings checked against the live run (found: $found)"

c=$(dc ps -q control-plane)
cfg=$(docker inspect -f '{{.Config.User}} {{.HostConfig.ReadonlyRootfs}} {{.HostConfig.CapDrop}} {{.HostConfig.SecurityOpt}}' "$c")
[ "$cfg" = "10030:10030 true [ALL] [no-new-privileges:true]" ] && ok "non-root, read-only root, no capabilities, no new privileges" ||
  not_ok "container hardening (found: $cfg)"
bind=$(docker inspect -f '{{range $p, $b := .NetworkSettings.Ports}}{{range $b}}{{.HostIp}}:{{.HostPort}} {{end}}{{end}}' "$c")
[ "$bind" = "127.0.0.1:$MG_CONTROL_PLANE_PORT " ] && ok "published on 127.0.0.1 only" || not_ok "published on 127.0.0.1 only (found: $bind)"
mounts=$(docker inspect -f '{{range .Mounts}}{{if eq .Type "volume"}}{{.Destination}}:{{.RW}} {{end}}{{end}}' "$c")
case "$mounts" in
  *:true*) not_ok "run volumes mounted read-only (found: $mounts)" ;;
  *) ok "run volumes mounted read-only ($mounts)" ;;
esac
# The token is in no container's configuration (environment, command, labels).
token=$(sed -n 's/^Authorization: Bearer //p' "$work/auth")
if docker inspect "$c" "$(dc ps -aq control-plane-secrets)" | grep -qF "$token"; then
  not_ok "the token is in no container's configuration"
else
  ok "the token is in no container's configuration"
fi
token=

echo "# $failures failure(s)"
[ "$failures" = 0 ]
