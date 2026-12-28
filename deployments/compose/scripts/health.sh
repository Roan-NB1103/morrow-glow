#!/bin/sh
# Report the health of every Playground service.
# Usage: scripts/health.sh [--wait SECONDS]
#   --wait SECONDS  keep checking until every service is healthy or SECONDS have passed
# Prints one line per service defined in compose.yaml: SERVICE STATE HEALTH.
# A one-shot job (label morrow-glow.role=job) is healthy when it has exited
# with code 0 (HEALTH "completed"); every other service when it is running and
# its health check passes.
# Exit 0 when every service is healthy, 1 when any is not (missing, stopped,
# starting, unhealthy, or a job that failed or has not finished), 2 on a usage
# error.
set -eu

wait_s=0
while [ $# -gt 0 ]; do
  case $1 in
    --wait) [ $# -ge 2 ] || { echo "error: --wait needs SECONDS" >&2; exit 2; }; wait_s=$2; shift 2 ;;
    -h|--help) awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "$0"; exit 0 ;;
    *) echo "error: unknown argument $1" >&2; exit 2 ;;
  esac
done
case $wait_s in ''|*[!0-9]*) echo "error: --wait needs a whole number of seconds" >&2; exit 2 ;; esac

scripts=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)

# report: print the table; return 0 if every service is healthy.
report() {
  services=$("$scripts/compose.sh" config --services | sort) || return 1
  # "|" separates the fields: health is empty for a container without a health check.
  states=$("$scripts/compose.sh" ps -a --format '{{.Service}}|{{.State}}|{{.Health}}|{{.ExitCode}}|{{.Labels}}') || return 1
  all_ok=0
  for s in $services; do
    line=$(printf '%s\n' "$states" | awk -F'|' -v s="$s" '$1 == s { print; exit }')
    state=$(printf '%s' "$line" | cut -d'|' -f2)
    health=$(printf '%s' "$line" | cut -d'|' -f3)
    code=$(printf '%s' "$line" | cut -d'|' -f4)
    case ",$(printf '%s' "$line" | cut -d'|' -f5-)," in
      *,morrow-glow.role=job,*) job=1 ;;
      *) job=0 ;;
    esac
    ok=1
    if [ -z "$state" ]; then
      state=missing health=-
    elif [ "$job" -eq 1 ]; then
      case $state:$code in
        exited:0) health=completed ok=0 ;;
        exited:*) health="failed:exit-$code" ;;
        *) health=not-finished ;;
      esac
    elif [ -z "$health" ]; then
      health=no-healthcheck
    elif [ "$state" = running ] && [ "$health" = healthy ]; then
      ok=0
    fi
    printf '%-20s %-10s %s\n' "$s" "$state" "$health"
    [ "$ok" -eq 0 ] || all_ok=1
  done
  return "$all_ok"
}

deadline=$(($(date +%s) + wait_s))
while :; do
  out=$(report 2>&1) && { printf '%s\n' "$out"; exit 0; }
  [ "$(date +%s)" -lt "$deadline" ] || break
  sleep 2 # seconds between reports
done
printf '%s\n' "$out"
exit 1
