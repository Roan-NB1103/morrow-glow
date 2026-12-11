#!/bin/sh
# Report the health of every Playground service.
# Usage: scripts/health.sh [--wait SECONDS]
#   --wait SECONDS  keep checking until every service is healthy or SECONDS have passed
# Prints one line per service defined in compose.yaml: SERVICE STATE HEALTH.
# Exit 0 when every service is running and healthy, 1 when any is not (missing,
# stopped, starting or unhealthy), 2 on a usage error.
set -eu

wait_s=0
while [ $# -gt 0 ]; do
  case $1 in
    --wait) [ $# -ge 2 ] || { echo "error: --wait needs SECONDS" >&2; exit 2; }; wait_s=$2; shift 2 ;;
    -h|--help) sed -n '2,7s/^# \{0,1\}//p' "$0"; exit 0 ;;
    *) echo "error: unknown argument $1" >&2; exit 2 ;;
  esac
done
case $wait_s in ''|*[!0-9]*) echo "error: --wait needs a whole number of seconds" >&2; exit 2 ;; esac

scripts=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)

# report: print the table; return 0 if every service is running and healthy.
report() {
  services=$("$scripts/compose.sh" config --services | sort) || return 1
  states=$("$scripts/compose.sh" ps -a --format '{{.Service}} {{.State}} {{.Health}}') || return 1
  all_ok=0
  for s in $services; do
    line=$(printf '%s\n' "$states" | awk -v s="$s" '$1 == s { print; exit }')
    state=$(printf '%s' "$line" | awk '{ print $2 }')
    health=$(printf '%s' "$line" | awk '{ print $3 }')
    if [ -z "$state" ]; then
      state=missing health=-
    elif [ -z "$health" ]; then
      health=no-healthcheck
    fi
    printf '%-10s %-10s %s\n' "$s" "$state" "$health"
    [ "$state" = running ] && [ "$health" = healthy ] || all_ok=1
  done
  return "$all_ok"
}

deadline=$(($(date +%s) + wait_s))
while :; do
  out=$(report 2>&1) && { printf '%s\n' "$out"; exit 0; }
  [ "$(date +%s)" -lt "$deadline" ] || break
  sleep 2
done
printf '%s\n' "$out"
exit 1
