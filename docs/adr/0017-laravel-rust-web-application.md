# ADR-0017: Laravel Rust as the web application layer

- Status: Proposed (2026-12-22); the choice, the dependency-check scope and the added licenses were decided by the founder in the agent session on 2026-12-22 after the spike below; Accepted once the validation plan passes
- Date: 2026-12-22
- Deciders: founder
- Related: ADR-0001 (one control plane is the product boundary; unchanged), `GRAND_DESIGN.md` ("Web UI" row and repository layout, changed by this record's PR); frame re-plan of 2026-12-22 (status PR #81); Rust 1.99.0 (#91); offline npm lockfile check (#87); React-only web shell and Overview screen (#88, #89), superseded

## Context

On 2026-12-22 the founder re-planned the work frame-first: within five days, every screen up to M6 is to be touchable as a **skeleton**, enough to judge the operation feel and the layout (charts, indicators, UI). The logo, screen perspective drafts and colour palette come from the founder later; the application layer, backend and service layer are deepened afterwards, interactively. The founder asked whether Laravel's Rust framework could host React components and shadcn/ui and talk to this project's service layer and API, and chose it as the base after the spike below.

Facts (retrieved 2026-12-22):

- **Laravel Rust** is the crate `laravel-rust`, 0.4.0, license MIT, `rust-version` 1.99, repository `github.com/laravel/rust-framework` (crates.io API). Laravel announced it as an open-source beta on 2026-12-01; releases before 1.0 may change APIs and configuration. The application skeleton is `github.com/laravel/rust` (commit `8b885b9`, 2026-12-21).
- It is built on **Axum `^0.8` and Tokio**; in the spike's lock file Axum resolves to 0.8.9, the version the Control Plane pins. Default features are `inertia` and `minijinja`; databases (`database-postgres`, `database-mysql`, `database-sqlite`), `redis`, `s3`, `sqs`, `ses`, `search`, `reverb` and `opentelemetry` are optional features.
- The skeleton's front end: Inertia 3.11 (`@inertiajs/react`), React 19.3, Tailwind CSS 4.3, TypeScript and Vite Plus 1.8 (`vite` aliased to `@voidzero-dev/vite-plus-core` 8.3.8001); its `.npmrc` sets `ignore-scripts=true`.
- **shadcn/ui** components are copied into the application as source (MIT). Its registry host `ui.shadcn.com` is not reachable from agent sessions; the same sources are in `github.com/shadcn-ui/ui` (spike: commit `b37b8de`, `apps/v4/registry/new-york-v4`).
- The 0.4 documentation describes Axum extractors and Tower layers in handlers but no way to mount an existing Axum `Router` into the application.

## Decision

The web UI is a Laravel Rust application in `apps/web`: Inertia pages written in React and TypeScript with shadcn/ui components, served by one Rust binary. It is a **client of the Control Plane**: its handlers call the Control Plane's versioned REST API over HTTP and pass the answers to the pages as props. It reads no other system and writes no platform data; ADR-0001's boundary (authorization, audit and policy in the Control Plane only) is unchanged.

1. **Own Cargo project.** `apps/web` has its own `[workspace]` and lock file, outside the core workspace, so the framework's dependency graph stays out of the core's crate-by-crate allowlist.
2. **Minimal configuration.** No PostgreSQL, Redis, SQS or other optional services; sessions in encrypted cookies, synchronous queue, in-memory cache. If the framework still needs a database, SQLite holds framework tables only, never platform data. Inertia server-side rendering off: no Node.js process at run time.
3. **Guardrails.** Binds `127.0.0.1` (the framework's default outside Laravel Cloud; the start script refuses another host); pages load nothing from other hosts (the skeleton's web-font links are removed); OpenTelemetry is not compiled in; `APP_KEY` is generated locally into a git-ignored file and is never defaulted; `APP_DEBUG=false` outside development.
4. **Dependency checks.** `apps/web` has its own `deny.toml`: licenses (the core's Apache-2.0, MIT and Unicode-3.0, plus **BSD-3-Clause, ISC, Zlib and CDLA-Permissive-2.0**, founder decision 2026-12-22), sources (crates.io only) and advisories; no per-crate allowlist (the core keeps its own). npm: lock file version 3 with SHA-512 integrity, `ignore-scripts`, registry.npmjs.org only, licenses checked by `tools/npm_lockfile.py` (#87).
5. **shadcn/ui sources** are copied from the official repository at a pinned commit, recorded with their paths.
6. **Toolchain.** The repository pins Rust 1.99.0 (#91).

## Upstream verification

| Item | Value | Evidence (command, URL, date) |
|---|---|---|
| Version | `laravel-rust` 0.4.0; skeleton `laravel/rust` at `8b885b9` | crates.io API `crates/laravel-rust`; `git clone`, 2026-12-22 |
| License (SPDX) | MIT (framework, skeleton, shadcn/ui); npm runtime packages MIT or Apache-2.0 | crates.io `license`; `LICENSE.md` files; `package.json` `license` fields, 2026-12-22 |
| Licenses in the Rust graph | 363 packages (all features and targets): Apache-2.0, MIT, Unicode-3.0, BSD-3-Clause, ISC, Zlib, CDLA-Permissive-2.0, 0BSD, Unlicense, BSL-1.0, MIT-0, CC0-1.0, mostly as alternatives | `cargo metadata`, tallied by `license` field, 2026-12-22 |
| Telemetry / phone-home defaults | No outbound connection from the server (its sockets: the listener and one connection to the Control Plane) or from the browser (Playwright request log) during the spike; OpenTelemetry is an optional feature, off by default | `/proc/<pid>/fd` mapped to `/proc/net/tcp`; `overview-*.png` run, 2026-12-22 |
| Default credentials / bindings | Listens on `127.0.0.1:8000` by default (`::` only on Laravel Cloud); `APP_KEY` required, generated by the CLI, no built-in default | `crates/core/src/config/server.rs` tests; `docs/installation.md`; listener in `/proc/net/tcp`, 2026-12-22 |
| Security notices | None found for `laravel-rust` (crate published 2026-11-29) | crates.io, 2026-12-22; advisories are checked by cargo-deny in the application's PR |

## Spike (2026-12-22, outside the repository)

The skeleton, reduced to the `database-sqlite` feature, built with Rust 1.99.0 in 72 s. One handler (about 20 lines) calls `GET /api/v1/overview` of the Control Plane (running on the connectors' demo fixtures) with the framework's HTTP client and renders an Inertia page; the page uses seven shadcn/ui components (card, badge, table, button, chart with Recharts, progress, separator). Desktop and phone screenshots show 7/8/6 tables per layer, the dbt build with 116 of 116 tests passed and the last dlt load. Refresh reloads the props; with the Control Plane stopped, the page shows "Control Plane unavailable" with the connection error. Front-end type check and build passed (Overview chunk 398 kB, 118 kB gzip).

## Consequences

- **Positive:** React and shadcn/ui for the founder's design; data passed as typed props from Rust handlers, so the browser talks only to the web application; Axum underneath, like the Control Plane; Laravel's conventions (sessions, validation, authentication) are there when the application layer is deepened.
- **Negative:** a beta (0.x) with breaking changes expected before 1.0; a second Rust project with about 360 crates and about 290 npm packages; Node.js needed to build (not to run); longer builds.
- **Changed elsewhere:** `GRAND_DESIGN.md` and ADR-0001's layout name the Laravel Rust application for `apps/web`; #88 and #89 (a Vite-only React application in the same place) are superseded.
- **Known limitations:** no sign-in in the frame (loopback only, D007); the Control Plane's base URL is configuration, not discovery.

## Validation plan

1. `apps/web` builds from its lock files (`cargo build --locked`, `npm ci`); its cargo-deny check (licenses, sources, advisories) and `tools/npm_lockfile.py` pass.
2. The Overview page renders the Control Plane's answer; with the Control Plane stopped it shows the error state.
3. Only `127.0.0.1` is bound; the start script refuses another `SERVER_HOST`; without `APP_KEY` the application does not start.
4. No request leaves `127.0.0.1` during a scripted walk through every screen (browser request log and server sockets); the built assets contain no other host.
5. Every screen at desktop and phone width; axe reports no violations.

## Replacement path

The contract is the Control Plane's OpenAPI document. The pages are plain React components with shadcn/ui; if Laravel Rust is abandoned, relicensed or fails validation, they move to a React application built by Vite and served by the Control Plane or a static server (the shape of #88 and #89), and the handlers' API calls move to the browser.
