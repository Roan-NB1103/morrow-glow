# Web UI

The morrow-glow web application: React and TypeScript, built with Vite. It reads only the Control Plane API (`crates/control-plane`, `/api/v1`); it is not coupled to any upstream component's own UI (`GRAND_DESIGN.md` §2).

Status: application frame (roadmap "Re-plan 2026-12-22"). The navigation lists every planned screen; screens that do not exist yet say so.

Screens: **Overview** (`GET /api/v1/overview`: tables per layer, the newest dbt run and dlt load, problems reading run artifacts).

## Commands

Node.js 22.12 or later.

```sh
cd apps/web
npm ci              # locked versions; install scripts are off (.npmrc)
npm run dev         # http://127.0.0.1:5173, /api forwarded to 127.0.0.1:8090
npm run typecheck && npm run lint && npm test
npm run build       # static files in dist/
```

To see data, start the Control Plane first, for example on the connectors' fixtures (`cargo run -p morrow-glow-control-plane -- --help` lists the options).

The pre-commit hook `web-app` (`tools/web-check.sh`) runs the type check, lint and tests; `npm-lockfile` checks the lockfile (`tools/npm_lockfile.py`).

## Guardrails

- TypeScript `strict` with `noUncheckedIndexedAccess` and `exactOptionalPropertyTypes`; ESLint `strictTypeChecked`, React hooks rules and `jsx-a11y` strict; no warnings allowed.
- Every screen has an axe-core test. Colour contrast needs a real browser and is checked in the end-to-end test (frame day 5).
- The dev server binds to loopback only and forwards `/api` to the Control Plane, so UI and API share one origin and the API needs no CORS.
- Only React and React DOM are shipped in the build; everything else is a build or test tool.
