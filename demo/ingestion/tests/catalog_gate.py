"""Test-only proxy in front of the Polaris catalog that stops a load at a chosen commit.

tests/integration.sh points a real ingestion run at this proxy to interrupt it
between two table commits (README.md, "Tests"). The proxy forwards every request
to the catalog until the Nth request that appends a snapshot to a table (an Iceberg
commit with an "add-snapshot" update). That request trips it:

- mode "before": the commit is not forwarded; the catalog never sees it;
- mode "after": the commit is forwarded and the catalog applies it, but the
  catalog's answer is never passed back to the client.

From then on, nothing is forwarded or answered. Once the requests forwarded before
the trip have finished, the proxy prints one line starting with "tripped", and the
test kills the ingestion process.

It prints table names and status codes only: never headers (bearer tokens) or
bodies (the token request carries the client secret). Standard library only.
"""

from __future__ import annotations

import argparse
import http.client
import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, NoReturn
from urllib.parse import unquote, urlsplit

# Iceberg REST "commit table": POST {prefix}/v1/{warehouse}/namespaces/{namespace}/tables/{table}
COMMIT = re.compile(r"^/api/catalog/v1/[^/]+/namespaces/([^/]+)/tables/([^/]+)$")
# Not passed on: hop-by-hop headers, and those the proxy sets itself.
DROPPED = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
}


def say(text: str) -> None:
    print(text, flush=True)


def appended_table(method: str, path: str, body: bytes) -> str | None:
    """The table that this request appends a snapshot to, if it is such a commit."""
    match = COMMIT.match(urlsplit(path).path)
    if method != "POST" or not match:
        return None
    try:
        request = json.loads(body)
    except ValueError:
        return None
    updates = request.get("updates", []) if isinstance(request, dict) else []
    if not any(isinstance(u, dict) and u.get("action") == "add-snapshot" for u in updates):
        return None
    return f"{unquote(match.group(1))}.{unquote(match.group(2))}"


class Gate:
    def __init__(self, upstream: str, mode: str, at: int) -> None:
        parts = urlsplit(upstream)
        if parts.scheme != "http" or not parts.hostname:
            raise SystemExit(f"error: --upstream must be an http:// URL, got {upstream!r}")
        self.host, self.port = parts.hostname, parts.port or 80
        self.mode, self.at = mode, at
        self.cond = threading.Condition()
        self.appends = 0
        self.in_flight = 0
        self.tripped = False

    def forward(self, method: str, path: str, headers: dict[str, str], body: bytes) -> tuple[int, list[tuple[str, str]], bytes]:
        conn = http.client.HTTPConnection(self.host, self.port, timeout=120)
        try:
            conn.request(method, path, body=body or None, headers=headers)
            response = conn.getresponse()
            data = response.read()
            return response.status, response.getheaders(), data
        finally:
            conn.close()

    def settle(self) -> None:
        """Wait until every request forwarded before the trip has finished."""
        with self.cond:
            self.cond.wait_for(lambda: self.in_flight == 0)


def hold() -> NoReturn:
    """Never answer: the client waits until the test kills it."""
    while True:
        time.sleep(3600)


def handler(gate: Gate) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - signature of the base class
            pass  # request lines are not printed

        def relay(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            table = appended_table(self.command, self.path, body)
            with gate.cond:
                if gate.tripped:
                    action = "hold"
                else:
                    if table is not None:
                        gate.appends += 1
                    ordinal = gate.appends
                    if table is not None and ordinal == gate.at:
                        gate.tripped = True
                        action = f"trip {gate.mode}"
                    else:
                        action = "forward"
                    if action != "trip before":
                        gate.in_flight += 1
            if action == "hold":
                hold()
            if action == "trip before":
                gate.settle()
                say(f"tripped before commit {ordinal} ({table}): not forwarded")
                hold()

            headers = {k: v for k, v in self.headers.items() if k.lower() not in DROPPED}
            headers["Host"] = f"{gate.host}:{gate.port}"
            try:
                status, response_headers, data = gate.forward(self.command, self.path, headers, body)
            finally:
                with gate.cond:
                    gate.in_flight -= 1
                    gate.cond.notify_all()
            if action == "trip after":
                gate.settle()
                say(f"tripped after commit {ordinal} ({table}): the catalog answered {status}; answer withheld")
                hold()
            if table is not None:
                say(f"commit {ordinal} ({table}): forwarded, the catalog answered {status}")
            self.send_response(status)
            for key, value in response_headers:
                if key.lower() not in DROPPED:
                    self.send_header(key, value)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = relay

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--listen-port", type=int, required=True)
    parser.add_argument("--upstream", required=True, help="the catalog, http://HOST:PORT")
    parser.add_argument("--mode", choices=("before", "after"), required=True)
    parser.add_argument("--at", type=int, required=True, help="trip at this append commit (1 = the first)")
    args = parser.parse_args()
    if args.at < 1:
        parser.error("--at must be 1 or more")
    gate = Gate(args.upstream, args.mode, args.at)
    server = ThreadingHTTPServer(("0.0.0.0", args.listen_port), handler(gate))  # noqa: S104 - test network only
    server.daemon_threads = True
    say(f"listening on port {args.listen_port}; trips {args.mode} append commit {args.at}")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
