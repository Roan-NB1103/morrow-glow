# Control Plane, part 2: Host check, security headers, 405

Date 2026-12-22 (JST). Draft PR from `claude/m4-control-plane-guard`, stacked on part 1 (#82). M4, frame day 1.

- A request whose `Host` header names a host that is not allowed gets 403 `host_not_allowed`, so a web page cannot reach the API through a DNS name that resolves to loopback (DNS rebinding). Allowed by default: `localhost`, `127.0.0.1`, `[::1]`, any port. `--allowed-host NAME` (repeatable) adds a name, for example the Codespaces forwarding host, whose proxy keeps the original `Host`.
- Every response, errors included, carries the headers of the OWASP REST Security Cheat Sheet that apply to plain HTTP on loopback: `Cache-Control: no-store`, `Content-Security-Policy: frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`. No CORS headers.
- A method other than GET on a known path gets 405 `method_not_allowed` as problem details.

Evidence: `cargo test -p morrow-glow-control-plane` (4 tests over HTTP on 127.0.0.1: headers on success and errors, 404/405 problems, refused and accepted `Host` values including an empty one and `localhost.evil.example`, loopback-only parsing); clippy `-D warnings` and fmt clean.
