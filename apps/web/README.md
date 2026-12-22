# Web UI (`apps/web`)

The web UI of the application frame: a [Laravel Rust](https://github.com/laravel/rust-framework) application whose pages are React components rendered through Inertia (ADR-0017). It is a **client of the Control Plane**: each page handler calls the Control Plane's REST API and passes the answer to the page as props. It reads no other system and writes no platform data.

Status: frame skeleton (roadmap "Re-plan 2026-12-22"), built in small pull requests: the Rust application (this one), the front-end build, then the Overview page, the layout and the other screens. The visual design comes from the founder later.

## Run it

Needs Rust 1.99.0 (from `rust-toolchain.toml` at the repository root).

```sh
cd apps/web
export APP_KEY="base64:$(head -c 32 /dev/urandom | base64)"
export APP_URL=http://127.0.0.1:8000
cargo run --locked          # serves http://127.0.0.1:8000; /up answers, pages follow
```

Known limitation until the front-end build arrives (next pull request): an unknown path answers 404 and logs that the Vite manifest is missing, because the error page is rendered through the Inertia view.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `APP_KEY` | none; the application does not start without it | Key for encrypted cookies and sessions. Generate it locally; never commit it. |
| `APP_URL` | `http://localhost:8000` | The only host name the application answers to (other `Host` headers get `400`). Set it to the address you open in the browser. |
| `SERVER_HOST`, `SERVER_PORT` | `127.0.0.1`, `8000` | Listening address. Keep it on loopback: the frame has no sign-in (D007). |
| `APP_ENV`, `APP_DEBUG` | `production`, `false` | Keep `APP_DEBUG=false` outside development: it shows error details. |

Sessions are encrypted cookies; there is no database, queue or cache service.

## Guardrails (ADR-0017)

- Loopback only by default; `APP_URL` limits the accepted `Host` header.
- Pages load nothing from other hosts: the skeleton's web-font links are removed from `resources/views/app.html`.
- No telemetry: OpenTelemetry is an optional framework feature and is not compiled in (`docs/security/telemetry-inventory.md`).
- Rust dependencies: own workspace, lock file and `deny.toml` (licenses, sources, advisories; Linux and macOS targets), checked with `tools/cargo-deny.sh --manifest-path apps/web/Cargo.toml` from the repository root (pre-commit runs the offline checks).

## Checks

```sh
cargo fmt --check && cargo clippy --all-targets --locked -- -D warnings && cargo test --locked
```

## Provenance

Derived from the Laravel Rust application skeleton, [`laravel/rust`](https://github.com/laravel/rust) at commit `8b885b91778d23800fe3cc73508d0e48315ad3b5` (MIT; notice in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)). Kept: the application builder, the Inertia middleware, the test setup and the HTML view. Removed: database, migrations, models, authentication, events, queues, scheduled tasks, broadcasting, the API route, the welcome page and its artwork, the favicon, the web-font links, `mimalloc`, and the agent instruction files that ship with the skeleton.
