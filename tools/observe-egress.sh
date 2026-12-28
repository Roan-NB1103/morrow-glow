#!/bin/sh
# Observe the outbound network activity of a container image.
#
# Usage: sudo tools/observe-egress.sh [-t SECONDS] [-x COMMAND] -- [DOCKER_RUN_OPTIONS...] IMAGE [ARGS...]
#   -t SECONDS  how long to observe after start (default 60)
#   -x COMMAND  shell command run on the host after start, e.g. to exercise the service;
#               $EGRESS_CONTAINER holds the container name
#
# A holder container owns a fresh network namespace on its own bridge network; tcpdump
# captures inside that namespace before the target container starts in it, so DNS
# queries to Docker's embedded resolver and every outbound attempt from start-up on are
# recorded, whether or not the destination is reachable from this host.
#
# Prints the DNS names queried and the outbound TCP/UDP destinations. Exit 0 when there
# were none, 1 when there were, 2 when the observation itself failed or is incomplete
# (setup error, capture not ready, or a target that exited with a non-zero code without
# any outbound activity being seen).
# Linux only; needs root (nsenter), tcpdump and docker.
set -eu

duration=60 # seconds the target runs; -t changes it
action=
while getopts t:x: opt; do
  case $opt in
    t) duration=$OPTARG ;;
    x) action=$OPTARG ;;
    *) exit 2 ;;
  esac
done
shift $((OPTIND - 1))
[ "${1:-}" = "--" ] && shift
[ $# -ge 1 ] || { echo "usage: $0 [-t SECONDS] [-x COMMAND] -- [DOCKER_RUN_OPTIONS...] IMAGE [ARGS...]" >&2; exit 2; }
for tool in docker tcpdump nsenter; do
  command -v "$tool" >/dev/null || { echo "error: $tool not found" >&2; exit 2; }
done

# Any small image with `sleep` works as namespace holder; PostgreSQL's pinned image is used
# because the Playground already pulls it.
holder_image=${EGRESS_HOLDER_IMAGE:-postgres:18.7-alpine@sha256:160c9d77c84f677c94b26bd4756374f9e5a482a2d225b727776e4d8ad864bf58}
id=egress-$$
work=$(mktemp -d)
tcpdump_pid=

# shellcheck disable=SC2329 # called through trap
cleanup() {
  [ -n "$tcpdump_pid" ] && kill "$tcpdump_pid" 2>/dev/null
  docker rm -f -v "$id-target" "$id-holder" >/dev/null 2>&1
  docker network rm "$id-net" >/dev/null 2>&1
  rm -rf "$work"
}
trap cleanup EXIT
# A handled signal would otherwise resume the script after cleanup.
trap 'exit 130' INT
trap 'exit 143' TERM
die() { echo "error: $*" >&2; exit 2; }  # exit 1 is reserved for "something observed"

docker network create "$id-net" >/dev/null || die "cannot create network $id-net"
docker run -d --name "$id-holder" --network "$id-net" --entrypoint sleep "$holder_image" infinity >/dev/null ||
  die "cannot start the holder container"
pid=$(docker inspect -f '{{.State.Pid}}' "$id-holder") || die "cannot inspect the holder container"
own=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$id-holder")
nsenter -t "$pid" -n tcpdump -i any -nn -U -w "$work/capture.pcap" 2>"$work/tcpdump.log" &
tcpdump_pid=$!
# Start the target only once tcpdump is capturing; a late capture would miss start-up
# lookups and report "none" for an image that does phone home.
tries=0
until grep -q 'listening on' "$work/tcpdump.log" 2>/dev/null; do
  kill -0 "$tcpdump_pid" 2>/dev/null || die "tcpdump did not start: $(cat "$work/tcpdump.log")"
  tries=$((tries + 1))
  [ "$tries" -le 100 ] || die "tcpdump not capturing after 10 s" # 100 tries, 0.1 s apart
  sleep 0.1
done

docker run -d --name "$id-target" --network "container:$id-holder" "$@" >/dev/null || die "cannot start the target container"
echo "# observing $id-target for ${duration}s (container address $own)"
if [ -n "$action" ]; then
  EGRESS_CONTAINER="$id-target" sh -c "$action" >"$work/action.log" 2>&1 || echo "# action exited non-zero (see output below)"
  sed 's/^/# action: /' "$work/action.log"
fi
sleep "$duration"
state=$(docker inspect -f '{{.State.Status}} (exit code {{.State.ExitCode}})' "$id-target")
echo "# target state after observation: $state"
exit_code=$(docker inspect -f '{{.State.ExitCode}}' "$id-target")
kill "$tcpdump_pid" 2>/dev/null
wait "$tcpdump_pid" 2>/dev/null || true
tcpdump_pid=

tcpdump -nn -r "$work/capture.pcap" 2>/dev/null >"$work/packets.txt" || { echo "error: no capture" >&2; exit 2; }
# DNS questions. Docker's embedded resolver (127.0.0.11) is reached through a NAT-ed
# port, so those packets are decoded as DNS explicitly; other resolvers use port 53.
{
  tcpdump -nn -r "$work/capture.pcap" -T domain 'udp and dst host 127.0.0.11' 2>/dev/null
  tcpdump -nn -r "$work/capture.pcap" 'dst port 53 and not dst host 127.0.0.11' 2>/dev/null # DNS
} | sed -n 's/.* [0-9]*[+%]* [A-Z][A-Z0-9]*? \([^ ]*\) .*/\1/p' |  # any query type (A?, MX?, SVCB?, ...)
  grep -v '\.127\.in-addr\.arpa\.$' | sort -u >"$work/dns.txt" || true  # loopback reverse lookups are local
# Outbound attempts: TCP SYNs and UDP datagrams to anything but loopback (which includes
# the embedded resolver) and the container's own address (inbound traffic, e.g. from -x).
# The gateway is the host itself, so attempts to reach it are reported. IPv4 only.
awk -v p="$own." '
  / > / {
    for (i = 1; i <= NF; i++) if ($i == ">") { dst = $(i + 1); break }
    sub(/:$/, "", dst)
    if (dst ~ /^127\./ || index(dst, p) == 1) next # loopback or own address
    if ($0 ~ /Flags \[S\]/ || $0 ~ / UDP, / || $0 ~ /\.53: /) print dst
  }' "$work/packets.txt" | sed 's/\.\([0-9]*\)$/:\1/' | sort | uniq -c >"$work/outbound.txt"

echo "DNS names queried:"
if [ -s "$work/dns.txt" ]; then sed 's/^/  /' "$work/dns.txt"; else echo "  none"; fi
echo "Outbound connection attempts (count destination):"
if [ -s "$work/outbound.txt" ]; then sed 's/^/  /' "$work/outbound.txt"; else echo "  none"; fi
echo "# packets captured: $(wc -l <"$work/packets.txt")"
if [ -s "$work/dns.txt" ] || [ -s "$work/outbound.txt" ]; then exit 1; fi
if [ "$exit_code" -ne 0 ]; then
  echo "# observation incomplete: the target exited with code $exit_code, so its normal code paths may not have run" >&2
  exit 2
fi
exit 0
