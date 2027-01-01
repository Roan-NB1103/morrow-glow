#!/bin/sh
# End-to-end test of the one-command start (founder decision 2026-12-25):
# `morrow-glow up` from a checkout, in a throwaway Compose project.
#
#   deployments/compose/tests/one-command.sh
#
# 1. `up` generates the credentials and the demo data, builds the images
#    and starts every service; `status` reports each part running;
# 2. the only published port is the web UI's, on 127.0.0.1; it answers and
#    sends a page without a session to the sign-in; `token` prints the token;
# 3. the ontology is installed in the background: `/features` says so, and the
#    running Control Plane uses it without a restart;
# 4. a second `up` builds nothing and changes nothing: the same credentials,
#    the same demo data files, the same containers;
# 5. `down` removes the containers and keeps the volumes; `status` then says
#    it is not running; `up` starts it again on the same catalog;
# 6. `up --with none` leaves the optional features out and keeps the rest.
# Needs Docker, cargo, and 2 to 40 minutes (the images are cached after the
# first build). MG_BUILD_CA_BUNDLE as for scripts/images.sh.
set -u
compose_dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$compose_dir/../.." && pwd)
project="mg-one-$$"
work=$(mktemp -d)
failures=0

export COMPOSE_PROJECT_NAME="$project" MG_COMPOSE_SECRETS_DIR="$work/secrets"
export MG_LANDING_DIR="$work/landing" MG_ONTOLOGY_DIR="$work/ontology"
export MG_WEB_PORT="${MG_TEST_WEB_PORT:-18002}"
web="http://127.0.0.1:$MG_WEB_PORT"

ok() { echo "ok - $1"; }
not_ok() { echo "not ok - $1"; failures=$((failures + 1)); }
show() { sed 's/^/#   /' "$@"; }

cleanup() {
  # Also stops an installation in the background.
  [ -z "${cli:-}" ] || mg down >/dev/null 2>&1 || true
  docker compose -p "$project" down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "# one-command test project $project"
if cargo build --quiet --locked -p morrow-glow-cli --manifest-path "$repo/Cargo.toml" >"$work/cargo.log" 2>&1; then
  cli="$(cargo metadata --format-version 1 --no-deps --manifest-path "$repo/Cargo.toml" |
    python3 -I -c 'import json,sys; print(json.load(sys.stdin)["target_directory"])')/debug/morrow-glow"
else
  not_ok "the CLI builds"; show "$work/cargo.log"; exit 1
fi
mg() { (cd "$repo/demo" && "$cli" "$@"); }

start=$(date +%s)
if mg up >"$work/up.log" 2>&1; then
  ok "morrow-glow up starts everything ($(($(date +%s) - start)) s)"
else
  not_ok "morrow-glow up"; show "$work/up.log"; exit 1
fi
grep -q "morrow-glow is running: $web" "$work/up.log" && ok "up prints the one URL, $web" ||
  not_ok "up prints the URL";
if mg status >"$work/status.log" 2>&1; then
  ok "status: every part running ($(tr '\n' ';' <"$work/status.log"))"
else
  not_ok "status: every part running"; show "$work/status.log"
fi

ports=$(docker ps --filter "label=com.docker.compose.project=$project" --format '{{.Label "com.docker.compose.service"}}={{.Ports}}' |
  grep -- '->' | sort)
# One published binding in the whole project: the web UI's, on loopback.
[ "$(printf '%s' "$ports" | grep -o -- '->' | wc -l)" -eq 1 ] &&
  printf '%s' "$ports" | grep -q "^web=.*127\.0\.0\.1:$MG_WEB_PORT->8000/tcp" &&
  ok "the web UI's port is the only one published, on 127.0.0.1" || not_ok "only the web UI publishes a port (found: $ports)"
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$web/up")
[ "$code" = 200 ] && ok "the web UI answers" || not_ok "the web UI answers (got $code)"
where=$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' --max-time 10 "$web/")
[ "$where" = "302 $web/sign-in" ] && ok "a page without a session goes to the sign-in" ||
  not_ok "a page without a session goes to the sign-in (got $where)"
length=$(mg token | tr -d '\n' | wc -c)
[ "$length" -ge 32 ] && ok "token prints the access token" || not_ok "token prints the access token (length $length)"
# Signed in with the token, the pages show the Control Plane's data, which the
# web UI fetches over the internal network (not an error card).
jar=$work/cookies
curl -s -o /dev/null -c "$jar" -b "$jar" --max-time 10 "$web/sign-in"
xsrf=$(awk '$6 == "XSRF-TOKEN" { print $7 }' "$jar" | python3 -I -c 'import sys, urllib.parse; print(urllib.parse.unquote(sys.stdin.read().strip()))')
signed=$(mg token | tr -d '\n' | curl -s -o /dev/null -w '%{http_code} %{redirect_url}' -c "$jar" -b "$jar" --max-time 10 \
  -H "X-XSRF-TOKEN: $xsrf" --data-urlencode token@- "$web/sign-in")
[ "$signed" = "302 $web/overview" ] && ok "signing in with the token opens the overview" ||
  not_ok "signing in with the token opens the overview (got $signed)"
feature() { # the state of a feature, as the web UI tells the browser
  curl -s -b "$jar" --max-time 20 "$web/features" |
    python3 -I -c 'import json,sys; print(next(f["state"] for f in json.load(sys.stdin)["features"] if f["name"] == sys.argv[1]))' "$1"
}
waited=0
while [ "$(feature ontology)" = installing ] && [ "$waited" -lt 2400 ]; do sleep 5; waited=$((waited + 5)); done # seconds
[ "$(feature ontology)" = installed ] && ok "the ontology is installed in the background ($waited s after up)" ||
  not_ok "the ontology is installed in the background (got $(feature ontology))"
for page in overview catalog ontology pipelines metrics; do
  body=$(curl -s -b "$jar" --max-time 60 "$web/$page")
  if printf '%s' "$body" | grep -q 'the Control Plane answered\|Control Plane unavailable'; then
    not_ok "the $page page shows the Control Plane's data ($(printf '%s' "$body" | grep -o 'the Control Plane answered[^&"]*' | head -1))"
  else
    ok "the $page page shows the Control Plane's data"
  fi
done

state() { # credentials, demo data and container ids, as one checksum
  { sha256sum "$MG_COMPOSE_SECRETS_DIR/compose.env"
    find "$MG_LANDING_DIR" -type f -exec sha256sum {} + | sort
    docker ps -q --no-trunc --filter "label=com.docker.compose.project=$project" | sort
  } | sha256sum
}
before=$(state)
if mg up >"$work/up2.log" 2>&1 && [ "$(state)" = "$before" ] && ! grep -q "Build" "$work/up2.log"; then
  ok "a second up keeps the credentials, the demo data and the containers"
else
  not_ok "a second up changes nothing"; show "$work/up2.log"
fi

if mg down >"$work/down.log" 2>&1; then
  left=$(docker ps -aq --filter "label=com.docker.compose.project=$project" | wc -l)
  volumes=$(docker volume ls -q --filter "label=com.docker.compose.project=$project" | wc -l)
  [ "$left" -eq 0 ] && [ "$volumes" -gt 0 ] && ok "down removes the containers and keeps the $volumes volumes" ||
    not_ok "down keeps the volumes only (containers $left, volumes $volumes)"
else
  not_ok "morrow-glow down"; show "$work/down.log"
fi
mg status >"$work/status2.log" 2>&1
code=$?
[ "$code" = 1 ] && grep -q "not running" "$work/status2.log" && ok "status after down: not running, exit status 1" ||
  not_ok "status after down (exit $code)"
if mg up >"$work/up3.log" 2>&1 && mg status >/dev/null 2>&1; then
  ok "up after down starts it again"
else
  not_ok "up after down"; show "$work/up3.log"
fi

if mg up --with none >"$work/up4.log" 2>&1 && [ "$(feature metrics) $(feature ontology)" = "not_installed not_installed" ]; then
  ok "up --with none leaves the optional features out"
else
  not_ok "up --with none (got $(feature metrics) $(feature ontology))"; show "$work/up4.log"
fi
for page in catalog pipelines editor; do
  curl -s -b "$jar" --max-time 60 "$web/$page" | grep -q 'the Control Plane answered\|Control Plane unavailable' &&
    not_ok "the $page page works without them" || ok "the $page page works without them"
done

if [ "$failures" -eq 0 ]; then echo "# all checks passed"; else echo "# $failures check(s) failed"; fi
[ "$failures" -eq 0 ]
