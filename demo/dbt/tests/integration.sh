#!/bin/sh
# End-to-end test of the Silver and Gold models (README.md, "Tests"): a
# throwaway Playground stack, the batches of a small generator configuration
# loaded into Bronze by the dlt ingestion, and dbt building Silver and Gold as
# mg_writer. MG_TEST_GENERATOR_CONFIG chooses the configuration: small (the
# default) or small-cdc, the same data with customers and products as change
# logs with deletes (ADR-0016); run the test with both.
#
#   1. days 1 to 5 arrive and are loaded; dbt builds Silver and Gold (the
#      returns table is created empty: no batch has returns yet);
#   2. day 7 is loaded before day 6 (out of order); dbt runs;
#   3. days 6, 8 and 9 are loaded; dbt builds again; a further build changes
#      nothing, and --full-refresh is ignored instead of leaving a table behind;
#   4. the capture scenario switches the capture mode of customers, starting
#      with a full load (tests/capture_scenario.py), then Silver and Gold are
#      rebuilt from Bronze into new namespaces and compared with the live ones
#      (scripts/rebuild.sh).
#
# After steps 1 to 3 Silver and Gold are read as mg_reader and compared with what
# the landing files say they must hold, computed independently of the models:
# the latest version per key, the change logs' current state and versions and
# their record times (tests/check_silver.py); the SCD2 windows, local dates in
# the store's time zone and the facts (tests/check_gold.py); and, when every
# batch up to the latest is loaded, the generator's ground truth and fixtures,
# and the as-of queries at instants, period ends and record times
# (tests/check_asof.py).
#
# Needs on the host: docker with compose, python3 3.11+, uv (or pip), curl,
# gzip and sha256sum. With root, tcpdump and nsenter it also captures the dbt
# container's outbound traffic; without them that part is skipped.
# MG_DBT_RUNTIME and MG_INGEST_SITE reuse installed directories
# (scripts/install-runtime.sh, demo/ingestion/scripts/install-packages.sh).
#
# Prints TAP-style lines; exits 1 if any check fails. Removes the project, its
# volumes and all generated files at the end; with MG_TEST_REPORT_DIR set, the
# capture scenario's report (Markdown) is copied there first.
set -u
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
compose_dir=$repo/deployments/compose
ingestion=$repo/demo/ingestion
project="mg-dbt-$$"
work=$(mktemp -d)
probe="$project-dbt"
failures=0
tcpdump_pid=

export COMPOSE_PROJECT_NAME="$project" MG_COMPOSE_SECRETS_DIR="$work/secrets"
export MG_DBT_DIR="$dir" MG_INGESTION_DIR="$ingestion" MG_LANDING_DIR="$work/landing"
# The stack publishes RustFS's S3 port on loopback; use one that does not clash.
export MG_RUSTFS_S3_PORT="${MG_TEST_S3_PORT:-19730}"
generator_config=${MG_TEST_GENERATOR_CONFIG:-small}
# The ingestion's configuration of each (the shipped bronze.toml declares customers
# and products change_log, as small-cdc and the demo's generator.toml write them;
# tests/bronze-timestamp.toml declares every table timestamp), and the scenario's
# direction.
case $generator_config in
  small) ingest_config=tests/bronze-timestamp.toml direction=timestamp_to_change_log ;;
  small-cdc) ingest_config=bronze.toml direction=change_log_to_timestamp ;;
  *)
    echo "MG_TEST_GENERATOR_CONFIG must be small or small-cdc, not $generator_config" >&2
    exit 2
    ;;
esac

dc() { "$compose_dir/scripts/compose.sh" --progress quiet -f "$ingestion/compose.ingest.yaml" -f "$dir/compose.dbt.yaml" "$@"; }
ok() { echo "ok - $1"; }
not_ok() { echo "not ok - $1"; failures=$((failures + 1)); }
show() { sed 's/^/#   /' "$@"; }

cleanup() {
  [ -n "$tcpdump_pid" ] && kill "$tcpdump_pid" 2>/dev/null
  docker rm -f -v "$probe" >/dev/null 2>&1 || true
  dc --profile dbt --profile ingest down -v --remove-orphans >/dev/null 2>&1 || true
  # `down -v` keeps volumes that only services of a profile use (dlt-runs).
  docker volume ls -q --filter "label=com.docker.compose.project=$project" | xargs -r docker volume rm >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "# dbt test project $project, generator configuration $generator_config"

# 1. The dbt runtime and the ingestion's packages, both from recorded hashes.
if [ -n "${MG_DBT_RUNTIME:-}" ]; then
  export MG_DBT_RUNTIME
elif "$dir/scripts/install-runtime.sh" "$work/dbt-runtime" >"$work/install-dbt.log" 2>&1; then
  export MG_DBT_RUNTIME="$work/dbt-runtime"
  ok "dbt runtime installed: dbt-oss, DuckDB library and extensions match their recorded hashes"
else
  not_ok "dbt runtime installed from recorded hashes"
  show "$work/install-dbt.log"
  exit 1
fi
if [ -n "${MG_INGEST_SITE:-}" ]; then
  export MG_INGEST_SITE
elif "$ingestion/scripts/install-packages.sh" "$work/ingest-site" >"$work/install-ingest.log" 2>&1; then
  export MG_INGEST_SITE="$work/ingest-site"
else
  not_ok "ingestion packages installed from requirements.txt with hashes"
  show "$work/install-ingest.log"
  exit 1
fi

# 2. The project parses with no network at all (definitions, Jinja, contracts).
image=$(sed -n 's/^  image: //p' "$dir/compose.dbt.yaml")
docker run --rm --network none --user 10020:10020 -e HOME=/tmp -e PYTHONPATH=/opt/morrow-glow/site \
  -e PYTHONDONTWRITEBYTECODE=1 -e DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false -e DO_NOT_TRACK=1 \
  -v "$MG_DBT_RUNTIME/site:/opt/morrow-glow/site:ro" -v "$dir:/opt/morrow-glow/dbt:ro" --entrypoint sh "$image" -c \
  'mkdir /tmp/p && cd /opt/morrow-glow/dbt && cp -R dbt_project.yml catalogs.yml macros models data-tests /tmp/p/ &&
   for extra in packages.yml vendor; do if [ -e "$extra" ]; then cp -R "$extra" /tmp/p/; fi; done &&
   sed "s/@MG_[A-Z_]*@/unused/" profiles.yml.in >/tmp/p/profiles.yml && cd /tmp/p && export DBT_PROFILES_DIR=/tmp/p &&
   exec python3 -s -c "import sys; sys.argv[0] = \"dbt\"; from dbt.cli.main import cli; cli()" parse' \
  >"$work/parse.out" 2>&1
if grep -q "Finished 'parse' successfully" "$work/parse.out" && ! grep -q 'warning' "$work/parse.out"; then
  ok "dbt parse succeeds offline, without warnings"
else
  not_ok "dbt parse succeeds offline, without warnings"
  show "$work/parse.out"
fi

# 2b. Packages: the project lists no package that dbt would fetch, only vendored
#     local ones (tests/check_packages.py). And a vendored package installs and
#     compiles with no network through entry.sh: a copy of the project with the
#     synthetic package tests/fixtures/mg_vendor_probe and a model that calls its
#     macro, run with dummy secrets.
python3 "$dir/tests/check_packages.py" check >"$work/packages.check"
cat "$work/packages.check"
failures=$((failures + $(grep -c '^not ok' "$work/packages.check")))
vp="$work/vendor-probe"
mkdir -p "$vp/vendor" "$vp/models/probe" "$vp/scripts" "$work/dummy-secrets"
cp -R "$dir/dbt_project.yml" "$dir/catalogs.yml" "$dir/profiles.yml.in" "$dir/macros" "$dir/models" "$dir/data-tests" "$vp/"
cp "$dir/scripts/entry.sh" "$vp/scripts/"
cp -R "$dir/tests/fixtures/mg_vendor_probe" "$vp/vendor/"
printf 'packages:\n  - local: vendor/mg_vendor_probe\n' >"$vp/packages.yml"
echo 'select {{ mg_vendor_probe.mg_vendor_probe_answer() }} as answer' >"$vp/models/probe/vendor_probe.sql"
for name in polaris_reader_secret rustfs_access_key rustfs_secret_key; do echo dummy >"$work/dummy-secrets/$name"; done
chmod -R a+rX "$vp" "$work/dummy-secrets"
docker run --rm --network none --user 10020:10020 --cap-drop ALL --security-opt no-new-privileges:true \
  --tmpfs /tmp:size=512m,uid=10020,gid=10020,mode=0700 -e HOME=/tmp -e PYTHONPATH=/opt/morrow-glow/site \
  -e PYTHONDONTWRITEBYTECODE=1 -e DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false -e DO_NOT_TRACK=1 \
  -e MG_POLARIS_PRINCIPAL=mg_reader -v "$vp:/opt/morrow-glow/dbt:ro" -v "$dir/runtime/adbc:/etc/adbc/drivers:ro" \
  -v "$MG_DBT_RUNTIME/site:/opt/morrow-glow/site:ro" -v "$MG_DBT_RUNTIME/duckdb:/opt/morrow-glow/duckdb:ro" \
  -v "$MG_DBT_RUNTIME/extensions:/tmp/.duckdb/extensions:ro" -v "$work/dummy-secrets:/run/secrets:ro" \
  --entrypoint /opt/morrow-glow/dbt/scripts/entry.sh "$image" compile --select vendor_probe >"$work/vendor-probe.out" 2>&1
if python3 "$dir/tests/check_packages.py" check --project "$vp" >"$work/vendor-probe.check" &&
  grep -q 'Installed mg_vendor_probe' "$work/vendor-probe.out" && grep -q 'select 42 as answer' "$work/vendor-probe.out"; then
  ok "a vendored local package installs and compiles with no network, through entry.sh (tests/fixtures/mg_vendor_probe)"
else
  not_ok "a vendored local package installs and compiles with no network, through entry.sh"
  show "$work/vendor-probe.check" "$work/vendor-probe.out"
fi

# 3. Landing batches of the configuration: days 1 to 5 first.
config="$repo/demo/generator/tests/$generator_config.toml"
python3 "$repo/demo/generator/generate.py" generate --config "$config" --out "$MG_LANDING_DIR" --through-day 5 >/dev/null
chmod -R a+rX "$work"
batches() { python3 "$ingestion/ingest.py" --config "$ingestion/$ingest_config" batches --landing "$MG_LANDING_DIR"; }
early=$(batches | cut -d' ' -f1)

# 4. The Playground stack with generated secrets, and the catalog bootstrap.
"$compose_dir/scripts/init-secrets.sh" >/dev/null
start=$(date +%s)
if dc up -d --wait --wait-timeout 240 >"$work/up.log" 2>&1 && dc wait lakehouse-bootstrap >>"$work/up.log" 2>&1; then
  ok "Playground stack starts and the lakehouse bootstrap completes ($(($(date +%s) - start)) s)"
else
  not_ok "Playground stack starts and the lakehouse bootstrap completes"
  show "$work/up.log"
  exit 1
fi

ingest() { dc run --rm --no-deps ingest --config "/opt/morrow-glow/ingestion/$ingest_config" "$@"; }
# A long-lived dbt container: the writer's commands run in it with docker exec,
# so that its network namespace can be observed throughout.
dc run -d --no-deps --name "$probe" --entrypoint sleep dbt infinity >/dev/null
writer() { docker exec "$probe" /opt/morrow-glow/dbt/scripts/entry.sh "$@"; }
reader() { dc run --rm --no-deps dbt-reader "$@"; }
# succeeded FILE: dbt's summary line says every node succeeded.
succeeded() { grep -qE '^Summary: ([0-9]+) total \| \1 success$' "$1"; }
summary() { grep -E '^Summary:' "$1" | tail -1; }
# outcome FILE KIND: the number of nodes of KIND (success, warn, error, ...) in dbt's summary line, 0 if none.
outcome() { summary "$1" | tr '|' '\n' | sed -n "s/^ *\([0-9][0-9]*\) $2 *$/\1/p" | grep . || echo 0; }
# same_rows A B: two dumps hold the same JSON result (dbt's log lines around it carry timings).
same_rows() { grep -q '^\[' "$1" && [ "$(grep '^\[' "$1")" = "$(grep '^\[' "$2")" ]; }
# dump LAYER FILE: dump the tables that tests/check_LAYER.py checks, as mg_reader.
dump() { reader show --output json --limit 1000000 --inline "$(python3 "$dir/tests/check_$1.py" dump-sql)" >"$2" 2>&1; }
# check LAYER NAME ARGS...: dump and compare (tests/check_silver.py, tests/check_gold.py).
check() {
  layer=$1
  name=$2
  shift 2
  if ! dump "$layer" "$work/$name-$layer.dump"; then
    not_ok "mg_reader dumps the $layer tables ($name)"
    show "$work/$name-$layer.dump"
    return
  fi
  python3 "$dir/tests/check_$layer.py" check --landing "$MG_LANDING_DIR" --dump "$work/$name-$layer.dump" "$@" \
    >"$work/$name-$layer.check"
  cat "$work/$name-$layer.check"
  failures=$((failures + $(grep -c '^not ok' "$work/$name-$layer.check")))
}
# check_both NAME ARGS...: Silver, then Gold.
check_both() {
  check silver "$@"
  check gold "$@"
}

observe=no
if [ "$(id -u)" = 0 ] && command -v tcpdump >/dev/null && command -v nsenter >/dev/null; then
  pid=$(docker inspect -f '{{.State.Pid}}' "$probe")
  subnet=$(docker network inspect "${project}_internal" -f '{{range .IPAM.Config}}{{.Subnet}}{{end}}')
  nsenter -t "$pid" -n tcpdump -i any -n -U --immediate-mode -w "$work/dbt.pcap" \
    "not (src net $subnet and dst net $subnet)" >"$work/tcpdump.log" 2>&1 &
  tcpdump_pid=$!
  i=0
  while ! grep -q 'listening on' "$work/tcpdump.log" && [ $i -lt 50 ]; do i=$((i + 1)); sleep 0.1; done
  grep -q 'listening on' "$work/tcpdump.log" && observe=yes
fi

# 5. Days 1 to 5 in Bronze; the first build creates the nine Silver and six
#    Gold tables. The ingestion writes a run report per load to the dlt-runs
#    volume, which dlt-runs-init gives to its user first (`--no-deps` does not
#    start it).
if ! dc run --rm --no-deps dlt-runs-init >"$work/runs-init.log" 2>&1; then
  not_ok "dlt-runs volume given to the ingest user"
  show "$work/runs-init.log"
  exit 1
fi
if ingest sync >"$work/sync-1.out" 2>"$work/sync-1.err"; then
  ok "Bronze: days 1 to 5 loaded"
else
  not_ok "Bronze: days 1 to 5 loaded"
  show "$work/sync-1.err"
  exit 1
fi
writer build >"$work/build-1.out" 2>&1
if succeeded "$work/build-1.out" && grep -q 'silver.returns (incremental)' "$work/build-1.out" &&
  grep -q 'gold.fct_order_items (incremental)' "$work/build-1.out"; then
  ok "first build as mg_writer: 9 Silver and 6 Gold models, their tests and unit tests ($(summary "$work/build-1.out")); returns created empty"
else
  not_ok "first build as mg_writer: Silver and Gold models and their tests"
  show "$work/build-1.out"
fi
# unit_tests FILE: the four unit tests of models/gold/_gold_unit_tests.yml ran and passed.
unit_tests() { [ "$(grep -c 'Passed unit_test' "$1")" = 4 ] && ! grep -q 'Failed unit_test' "$1"; }
if unit_tests "$work/build-1.out"; then
  ok "the 4 unit tests (SCD2 versions, their sequence order, version at order time, local dates and DST) pass"
else
  not_ok "the 4 unit tests (SCD2 versions, their sequence order, version at order time, local dates and DST) pass"
  grep 'unit_test' "$work/build-1.out" | show
fi
check_both after-day-5 --truth

# 6. Day 7 arrives before day 6. Only `run`: until day 6 is loaded, a few rows
#    of day 7 refer to customers that Bronze does not hold yet (their order
#    lines have no customer version in Gold until then, which the tests flag).
python3 "$repo/demo/generator/generate.py" generate --config "$config" --out "$MG_LANDING_DIR" >/dev/null
chmod -R a+rX "$MG_LANDING_DIR"
batches=$(batches | cut -d' ' -f1)
day6=$(echo "$batches" | sed -n 6p)
day7=$(echo "$batches" | sed -n 7p)
if ingest load --batch "$day7" >"$work/load-7.out" 2>"$work/load-7.err"; then
  ok "Bronze: day 7 ($day7) loaded before day 6"
else
  not_ok "Bronze: day 7 loaded before day 6"
  show "$work/load-7.err"
fi
writer run >"$work/run-2.out" 2>&1
if succeeded "$work/run-2.out"; then
  ok "incremental run after the out-of-order batch ($(summary "$work/run-2.out"))"
else
  not_ok "incremental run after the out-of-order batch"
  show "$work/run-2.out"
fi
check_both out-of-order --batches "$(echo "$early" "$day7" | tr ' \n' ',,' | sed 's/,*$//')"

# 7. The remaining days; every test passes again; Silver and Gold equal the
#    ground truth.
if ingest sync >"$work/sync-2.out" 2>"$work/sync-2.err"; then
  ok "Bronze: day 6 ($day6) and days 8 and 9 loaded"
else
  not_ok "Bronze: the remaining days loaded"
  show "$work/sync-2.err"
fi
writer build >"$work/build-3.out" 2>&1
if succeeded "$work/build-3.out"; then
  ok "build after all 9 days ($(summary "$work/build-3.out"))"
else
  not_ok "build after all 9 days"
  show "$work/build-3.out"
fi
for layer in silver gold; do
  reader show --output json --limit 100000 --inline "$(python3 "$dir/tests/check_$layer.py" types-sql)" \
    >"$work/types-$layer.out" 2>&1
  check "$layer" all-days --truth --types "$work/types-$layer.out"
done
# The metric golden query (golden/revenue_metrics.sql) on Gold, as mg_reader: its
# result must equal the recorded golden result of the configuration
# (golden/<configuration>.json), which tests/check_metrics.py also recomputes
# from the landing files and compares with the ground truth. small-cdc has the
# same orders, payments and returns as small, so the same metric values; its
# own file records its configuration's checksum, which check_metrics.py matches.
if reader show --output json --limit 100000 --inline "$(python3 "$dir/tests/check_metrics.py" dump-sql)" \
  >"$work/golden.dump" 2>&1; then
  python3 "$dir/tests/check_metrics.py" check --landing "$MG_LANDING_DIR" --golden "$dir/golden/$generator_config.json" \
    --dump "$work/golden.dump" >"$work/golden.check" 2>&1 || grep -q '^not ok' "$work/golden.check" ||
    echo "not ok - tests/check_metrics.py compares the golden query's result" >>"$work/golden.check"
  cat "$work/golden.check"
  failures=$((failures + $(grep -c '^not ok' "$work/golden.check")))
else
  not_ok "mg_reader runs the metric golden query"
  show "$work/golden.dump"
fi

# 7b. As-of queries (README.md, "As-of queries"; ADR-0016, "As-of rules"), as
#     mg_reader with the project's macros (macros/as_of.sql): the versions'
#     windows, the state at instants and at the end of each day in two time
#     zones, the state as known at the record time of the two earlier builds
#     (it must equal the current state their dumps held), and with change logs
#     the fixtures (tests/check_asof.py).
# asof COMMAND ARGS...: tests/check_asof.py with the landing files and the earlier dumps.
asof() {
  command=$1
  shift
  python3 "$dir/tests/check_asof.py" "$command" --landing "$MG_LANDING_DIR" \
    --past "after-day-5=$work/after-day-5-silver.dump" --past "out-of-order=$work/out-of-order-silver.dump" "$@"
}
if asof dump-sql >"$work/asof.sql" 2>"$work/asof-sql.err" &&
  reader show --output json --limit 1000000 --inline "$(cat "$work/asof.sql")" >"$work/asof.dump" 2>&1; then
  asof check --dump "$work/asof.dump" >"$work/asof.check" 2>&1 || grep -q '^not ok' "$work/asof.check" ||
    echo "not ok - tests/check_asof.py compares the as-of queries" >>"$work/asof.check"
  cat "$work/asof.check"
  failures=$((failures + $(grep -c '^not ok' "$work/asof.check")))
else
  not_ok "mg_reader runs the as-of queries"
  show "$work/asof-sql.err"
  show "$work/asof.dump"
fi

# 8. Repeats: a build with nothing new changes nothing; --full-refresh is ignored
#    (the models are incremental only), so no table is replaced or left behind.
writer build >"$work/build-4.out" 2>&1
dump silver "$work/repeat-silver.dump"
dump gold "$work/repeat-gold.dump"
if succeeded "$work/build-4.out" && same_rows "$work/all-days-silver.dump" "$work/repeat-silver.dump" &&
  same_rows "$work/all-days-gold.dump" "$work/repeat-gold.dump"; then
  ok "a build with no new Bronze rows leaves every Silver and Gold row as it was"
else
  not_ok "a build with no new Bronze rows leaves every Silver and Gold row as it was"
  show "$work/build-4.out"
fi
writer build --full-refresh >"$work/build-5.out" 2>&1
reader show --output json --limit 1000 --inline "select table_schema || '.' || table_name as t from information_schema.tables where table_catalog = 'lake' and table_schema in ('silver', 'gold') order by 1" >"$work/tables.out" 2>&1
dump silver "$work/full-refresh-silver.dump"
dump gold "$work/full-refresh-gold.dump"
tables=$(grep '^\[' "$work/tables.out" | tr -d '[]{}"' | sed 's/t://g')
if succeeded "$work/build-5.out" && same_rows "$work/all-days-silver.dump" "$work/full-refresh-silver.dump" &&
  same_rows "$work/all-days-gold.dump" "$work/full-refresh-gold.dump" &&
  [ "$tables" = "gold.dim_customer_scd2,gold.dim_date,gold.dim_product,gold.dim_store,gold.fct_order_items,gold.fct_payments,silver.customer_versions,silver.customers,silver.order_items,silver.orders,silver.payments,silver.product_versions,silver.products,silver.returns,silver.stores" ]; then
  ok "--full-refresh is ignored: same rows, no temporary table left in either namespace"
else
  not_ok "--full-refresh is ignored (tables: $tables)"
  show "$work/build-5.out"
fi

# 8b. Capture modes (README.md, "Capture modes"; tests/capture_scenario.py).
#     Hand-written customers batches after day 9 switch the capture mode of
#     customers: timestamp to change_log for small, change_log to timestamp for
#     small-cdc. Phase 1 is in the configured mode. Then bronze.toml is
#     switched: a batch in the new mode alone is refused, because a switch
#     starts with a full load (as Airbyte's refresh or Debezium's initial
#     snapshot); phase 2 is that full load, phase 3 a batch in the new mode;
#     phase 4 does not match the declaration and is refused. After phases 1 to
#     3 dbt builds, and the rows of the scenario's keys in Silver and Gold are
#     compared with expected rows written by hand. The landing files no longer
#     match what tests/check_silver.py derives from them (it knows one mode per
#     table), so those checks ran above, before the scenario.
scenario() { python3 "$dir/tests/capture_scenario.py" "$@"; }
report="$work/capture-scenario-$generator_config.md"
printf '# Capture scenario: %s (generator configuration %s)\n\n' "$direction" "$generator_config" >"$report"
switched="$work/bronze-switched.toml"
scenario config --base "$ingestion/$ingest_config" --direction "$direction" --phase 2 --out "$switched"
chmod a+r "$switched"
ingest_switched() {
  dc run --rm --no-deps -v "$switched:/opt/morrow-glow/bronze-switched.toml:ro" ingest \
    --config /opt/morrow-glow/bronze-switched.toml "$@"
}
scenario_files() { echo "$MG_LANDING_DIR/customers/$1.jsonl" "$MG_LANDING_DIR/_manifests/$1.json"; }
# refused PHASE DUMP PATTERN TEXT: the batch of PHASE is refused with PATTERN, and Bronze still equals DUMP.
refused() {
  scenario write --landing "$MG_LANDING_DIR" --direction "$direction" --phase "$1"
  chmod -R a+rX "$MG_LANDING_DIR"
  if ingest_switched sync >"$work/scenario-refused-$1.out" 2>"$work/scenario-refused-$1.err"; then
    not_ok "capture scenario: $4"
    show "$work/scenario-refused-$1.out"
  elif grep -qE "$3" "$work/scenario-refused-$1.err" &&
    reader show --output json --limit 100000 --inline "$(scenario dump-sql)" >"$work/scenario-refused-$1.dump" 2>&1 &&
    same_rows "$2" "$work/scenario-refused-$1.dump"; then
    ok "capture scenario: $4; Bronze is unchanged"
    { printf '## Refused: %s\n\n' "$4"; grep -E "$3" "$work/scenario-refused-$1.err" | sed "s|$work|<work>|g; s/^/    /" | head -1; printf '\n'; } >>"$report"
  else
    not_ok "capture scenario: $4, with the expected message, Bronze unchanged"
    show "$work/scenario-refused-$1.err"
  fi
  # shellcheck disable=SC2046 # two paths, no spaces
  rm -f $(scenario_files "$(date -d "2026-04-05 +$1 day" +%F)")
}
for phase in 1 2 3; do
  if [ "$phase" = 2 ]; then
    refused 3 "$work/scenario-1.dump" 'a change of capture mode starts with a full load' \
      "a batch in the new mode before a full load of customers is refused"
  fi
  scenario write --landing "$MG_LANDING_DIR" --direction "$direction" --phase "$phase"
  chmod -R a+rX "$MG_LANDING_DIR"
  if [ "$phase" = 1 ]; then load=ingest; else load=ingest_switched; fi
  case $phase in
    2) loaded=' as a full load, with customers declared in the other mode' ;;
    3) loaded=' in the new mode, after the full load' ;;
    *) loaded='' ;;
  esac
  if $load sync >"$work/scenario-$phase.out" 2>"$work/scenario-$phase.err" &&
    grep -q "\"batch\": \"$(date -d "2026-04-05 +$phase day" +%F)\"" "$work/scenario-$phase.out"; then
    ok "capture scenario, phase $phase: its customers batch loaded$loaded"
  else
    not_ok "capture scenario, phase $phase: its customers batch loaded$loaded"
    show "$work/scenario-$phase.out" "$work/scenario-$phase.err"
  fi
  writer build >"$work/scenario-build-$phase.out" 2>&1
  # Ties among whole rows: phase 1 has one for small; the timestamp batch of phase 3 has one for small-cdc.
  if [ "$direction" = timestamp_to_change_log ] || [ "$phase" = 3 ]; then ties=1; else ties=0; fi
  if grep -qiE 'warn[a-z]* +test +timestamp_ties_customers_raw_customers' "$work/scenario-build-$phase.out"; then warned=1; else warned=0; fi
  # Gold too: a late change across the switch is inserted into the history
  # (AUTO CDC, SCD Type 2; models/gold/dim_customer_scd2.sql), so no SCD2 test fails.
  if [ "$(outcome "$work/scenario-build-$phase.out" error)" = 0 ] && [ "$warned" = "$ties" ]; then
    ok "capture scenario, phase $phase: dbt builds ($(summary "$work/scenario-build-$phase.out")); ties listed: $ties"
  else
    not_ok "capture scenario, phase $phase: dbt builds; ties listed: $ties"
    show "$work/scenario-build-$phase.out"
  fi
  if reader show --output json --limit 100000 --inline "$(scenario dump-sql)" >"$work/scenario-$phase.dump" 2>&1; then
    scenario check --direction "$direction" --phase "$phase" --dump "$work/scenario-$phase.dump" --report "$report" \
      >"$work/scenario-$phase.check" 2>&1 || grep -q '^not ok' "$work/scenario-$phase.check" ||
      echo "not ok - tests/capture_scenario.py checks phase $phase" >>"$work/scenario-$phase.check"
    cat "$work/scenario-$phase.check"
    failures=$((failures + $(grep -c '^not ok' "$work/scenario-$phase.check")))
  else
    not_ok "mg_reader dumps the capture scenario's rows (phase $phase)"
    show "$work/scenario-$phase.dump"
  fi
done
if [ "$direction" = timestamp_to_change_log ]; then
  refusal='declares customers as change_log, but the batch.s manifest has no change events'
else
  refusal='declares customers as timestamp, but the batch carries change events'
fi
refused 4 "$work/scenario-3.dump" "$refusal" "phase 4: a batch that does not match the declaration is refused"
if [ -n "${MG_TEST_REPORT_DIR:-}" ]; then
  cp "$report" "$MG_TEST_REPORT_DIR/" && echo "# capture scenario report: $MG_TEST_REPORT_DIR/$(basename "$report")"
fi

# 8c. Rebuilding from Bronze (scripts/rebuild.sh, README.md "Rebuilding from
#     Bronze"): every model again from all of Bronze, into silver_rb and
#     gold_rb, as mg_writer; then compared table by table with the live tables
#     that the incremental runs above built, mode switch included.
if "$dir/scripts/rebuild.sh" _rb >"$work/rebuild.out" 2>&1; then
  ok "a rebuild from Bronze into silver_rb and gold_rb equals the live Silver and Gold tables, table by table"
else
  not_ok "a rebuild from Bronze equals the live Silver and Gold tables"
fi
show "$work/rebuild.out"

# 9. The docs site (scripts/docs.sh): generated as mg_reader, so compiling
#    cannot write; it describes every model, source and test; its embedded
#    configuration has telemetry off. The page loads DuckDB-WASM from the URL
#    in that configuration when viewed (README.md, "Docs").
if "$dir/scripts/docs.sh" "$work/docs" >"$work/docs.out" 2>&1 && [ -s "$work/docs/index.html" ]; then
  ok "dbt docs generate as mg_reader writes a static site ($(find "$work/docs" -type f | wc -l) files)"
else
  not_ok "dbt docs generate as mg_reader writes a static site"
  show "$work/docs.out"
fi
chmod -R a+rX "$work/docs" 2>/dev/null
meta=/docs/info_schema/v1
dc run --rm --no-deps -v "$work/docs:/docs:ro" dbt-reader show --output json --limit 10 --inline "select
  (select count(*) from '$meta/dbt.models.parquet') as models,
  (select count(*) from '$meta/dbt.sources.parquet') as sources,
  (select count(*) from '$meta/dbt.data_tests.parquet') as tests,
  (select count(*) from '$meta/dbt.models.parquet' where coalesce(description, '') = '') as models_without_description,
  (select count(*) from '$meta/dbt.models.parquet' where schema_name = 'gold' and description not like 'Grain:%') as gold_without_grain,
  (select count(*) from '$meta/dbt.node_columns.parquet' where node_unique_id like 'model.%' and data_type_declared is null) as columns_without_type" \
  >"$work/docs-meta.out" 2>&1
if [ "$(grep '^\[' "$work/docs-meta.out")" = '[{"models":15,"sources":8,"tests":200,"models_without_description":0,"gold_without_grain":0,"columns_without_type":0}]' ]; then
  ok "the docs describe all 15 models, 8 sources and 200 tests; every model has a description, every Gold model its grain, every column its type"
else
  not_ok "the docs describe every model, source and test"
  show "$work/docs-meta.out"
fi
if grep -q '"telemetry":{"enabled":false' "$work/docs/index.html"; then
  ok "the docs page's own telemetry client is off in its embedded configuration"
else
  not_ok "the docs page's own telemetry client is off in its embedded configuration"
fi
echo "# the docs page loads DuckDB-WASM from $(grep -o '"duckdb_cdn_base":"[^"]*"' "$work/docs/index.html" | cut -d'"' -f4) when viewed"

# 10. The reader principal cannot write Silver or Gold.
reader run --select stores dim_store >"$work/reader-write.out" 2>&1
if grep -q 'Forbidden' "$work/reader-write.out" && ! succeeded "$work/reader-write.out"; then
  ok "mg_reader cannot write: Polaris refuses its commit (403)"
else
  not_ok "mg_reader cannot write"
  show "$work/reader-write.out"
fi

# 11. Outbound traffic of the writer's runs.
if [ "$observe" = yes ]; then
  sleep 2
  kill -INT "$tcpdump_pid" 2>/dev/null
  wait "$tcpdump_pid" 2>/dev/null
  tcpdump_pid=
  tcpdump -n -r "$work/dbt.pcap" -T domain 'udp and dst host 127.0.0.11' 2>/dev/null |
    grep -o -E '(A|AAAA)\? [^ ]+' | sed 's/^.*? //; s/\.$//' | sort -u >"$work/names"
  echo "# DNS names looked up by the writer's runs: $(tr '\n' ' ' <"$work/names")"
  if [ "$(grep -cvxE 'polaris|rustfs' "$work/names")" = 0 ] && grep -qx polaris "$work/names"; then
    ok "dbt looks up only polaris and rustfs: no telemetry host, no CDN"
  else
    not_ok "dbt looks up only polaris and rustfs"
  fi
  if tcpdump -n -r "$work/dbt.pcap" 'tcp[tcpflags] & tcp-syn != 0 and tcp[tcpflags] & tcp-ack == 0' 2>/dev/null | grep -q .; then
    not_ok "no connection attempt leaves the stack network"
  else
    ok "no connection attempt leaves the stack network"
  fi
else
  echo "# outbound observation skipped (needs root, tcpdump and nsenter)"
fi

# 12. No secret value in any output, dbt's files, the docs site or the stack's logs.
docker cp -q "$probe:/tmp/project" "$work/dbt-files" 2>/dev/null || true
dc logs --no-color >"$work/stack.log" 2>&1
leaks=0
for name in MG_POSTGRES_PASSWORD MG_RUSTFS_ACCESS_KEY MG_RUSTFS_SECRET_KEY MG_POLARIS_DB_PASSWORD \
  MG_POLARIS_ROOT_SECRET MG_POLARIS_WRITER_SECRET MG_POLARIS_READER_SECRET; do
  value=$(sed -n "s/^$name=//p" "$MG_COMPOSE_SECRETS_DIR/compose.env")
  [ -n "$value" ] || { not_ok "secret $name was generated"; continue; }
  if grep -raqF "$value" "$work"/*.out "$work"/*.err "$work"/*.dump "$work/stack.log" "$work/dbt-files" "$work/docs" 2>/dev/null; then
    leaks=$((leaks + 1))
  fi
done
if [ "$leaks" -eq 0 ]; then
  ok "no secret value in any output, dbt's files, the docs site or the stack's logs"
else
  not_ok "$leaks secret value(s) in output, files or logs"
fi

if [ "$failures" -eq 0 ]; then echo "# all checks passed"; else echo "# $failures check(s) failed"; exit 1; fi
