# Web UI (`apps/web`)

The web UI of the application frame: a [Laravel Rust](https://github.com/laravel/rust-framework) application whose pages are React components rendered through Inertia (ADR-0017). It is a **client of the Control Plane**: each page handler calls the Control Plane's REST API and passes the answer to the page as props. It reads no other system and writes no platform data.

Status: frame skeleton (roadmap "Re-plan 2026-12-22"), built in small pull requests: the Rust application, the front-end build (Vite Plus, React, Tailwind CSS), then the Overview page, the layout and the other screens. Every page sits in a common layout (`resources/js/layouts/AppLayout.tsx`): the screen list on the left from the `md` width, a menu button with a drawer below it; screens not built yet are listed as planned (`resources/js/navigation.ts`). Pages: **Overview** (`/overview`, `/` redirects to it), **Catalog** (`/catalog`), **Lineage** (`/lineage`), **Ontology** (`/ontology`), **Metrics** (`/metrics`: the catalog; `/metrics/explore/{metric}`: one metric by time, group and filter, with every choice in the address, ADR-0025) and **Pipelines** (`/pipelines`: the pipelines with their schedules, Run now, the run history; each run's page `/pipelines/runs/{id}` shows its log, the orchestrator's events and the steps' raw output, live while it runs and kept afterwards, read through `/pipelines/runs/{id}/events` and `/output`, two JSON routes the page polls every second), each from its Control Plane endpoint with an error state when the Control Plane cannot answer, and **Agent audit** (`/agent-audit`) with labelled sample data. **Model editor** (`/editor`, ADR-0024): below. See the [operating guide](../../docs/frame/guide.md). The visual design comes from the founder later.

## The model editor

`/editor` is a text field for SQL with two lists beside it (in a drawer and a select on a narrow screen): **Tables**, the data that can be read, in all schemas, and **dbt models**, the definitions (SQL) that make the silver and gold tables; your own can be changed and deleted. You write a `SELECT`, run it (Ctrl or Cmd and Enter), read the rows as a table or a line or bar chart, save the query as a dbt model, and run that model or the whole pipeline. The page calls JSON routes of this app (`/editor/query`, `/editor/models/{schema}/{name}`, `/editor/runs`), which pass the request to the Control Plane; a refusal (400, 404, 409, 422) reaches the page with its status and reason, any other failure is a 502.

- **Tables have a schema and a name.** The same name may exist in several schemas, so lists, completion, paths and runs always use both, and nothing is assumed from a name. The list keeps the Control Plane's order: silver, gold, bronze. Only `bronze` is treated differently: the list says that it holds loaded rows with their history, and the first query and the example never read it.
- **The first query** counts rows per day of a built Gold table with a date and an amount (`exampleTable` in `resources/js/lib/sqlText.ts`), else of the next best table; it names no table in the code. While no table is built, the page says so above the list and in the place of the result, with a link to Pipelines for the first load.
- **Table list:** grouped by schema, with columns and their types; the filter finds tables and columns. Choosing a table writes its full name at the cursor, choosing a column its name; "Query" opens its first 100 rows in a new query. Without the list (`GET /api/v1/tables` fails) the page says why and the rest works.
- **Completion** offers every table with its full name, also when only the table's name is typed, and columns after a table or an alias. It reads the words after `FROM` and `JOIN` (`resources/js/lib/sqlText.ts`), not the grammar; the service decides what a query means. The list closes when the text field loses the focus, also one that is still on its way.
- **Warnings** stand beside the result and are marked in the text. For a name without its schema (`schema_missing`, `schema_ambiguous`) a button writes the full name in; for a name that several tables have there is one button for each. `reads_bronze` is a caution about the numbers and stands apart: its button writes the Silver table's name in, which changes the result, so "Write all" leaves it out, and the caution stays when only the schema is written. Without a Silver table there is no button. A mark goes when its text changes, and a name is replaced only where it still stands as it was sent.
- **Saving** asks only for the name. The schema and the tables it reads come from the answer to a run (`model`), so a text that changed since its last run is run first; the dialog then says, for example, "Saved as gold.store_sales. Reads silver.orders." A step that belongs to Silver is written as `CREATE TABLE silver.name AS SELECT`, which also fills the name in; the dialog says so when the query reads only Silver tables. SQL that cannot be saved, such as a query on Bronze, gets the service's reason instead of the form. After the save the page shows the tables the model depends on, and why the pipeline leaves a model out when it does.
- **Time limits** (`src/http/handlers/editor.rs`) are longer than the Control Plane's own: 50 s for a query, 110 s for a save or a delete. After 4 s the page says that it is still working.
- **Requests from other sites** get 403: the framework's `PreventRequestForgery` accepts a POST, PUT or DELETE only when the browser marks it same-origin or it carries the session's token, and the session cookie is `SameSite=Strict`.
- **The chart** draws at most 6 series (the largest) and 60 groups of bars, and says when it leaves some out. Rows with the same X are added up, which it also says.
- **Unsaved text** is asked about before a link, another model or a closed tab discards it. The browser's Back button inside the app is not covered.
- **Line numbers in errors:** the editor service runs a query inside another one, so DuckDB counts one line too many in all but syntax errors. The page corrects the number when it finds the quoted text in the editor.

## Run it

Users get this UI with the rest of the product from `morrow-glow up` ([CLI](../cli/README.md)): it runs in the product image `morrow-glow:local` beside the Control Plane (`deployments/compose/compose.control-plane.yaml`), at `http://127.0.0.1:8000`, the stack's only published port; its session key (`APP_KEY_FILE`) and its copy of the access token are generated secrets. Inside its container it listens on `0.0.0.0`, which it accepts only with `WEB_CONTAINER=true`; any other non-loopback `SERVER_HOST` is refused at start.

For developers, one command from the repository root starts the Control Plane (`127.0.0.1:8090`) and this UI (`127.0.0.1:8000`) on sample runs, the connectors' committed demo fixtures; Ctrl-C stops both:

```sh
tools/frame/start.sh
MG_DBT_RUNS=data/local/dbt-runs MG_DLT_RUNS=data/local/dlt-runs tools/frame/start.sh   # your exported Playground runs
```

It builds what is missing, generates `APP_KEY` for that start only (never printed or saved) and refuses to start if either port is busy. To run the parts by hand:

Needs Rust 1.99.0 (from `rust-toolchain.toml` at the repository root) and Node.js 22.18 or later, to build the pages only. The Control Plane must be running on `127.0.0.1:8090` (`morrow-glow-control-plane`, `crates/control-plane`); without it the Overview page shows "Control Plane unavailable".

```sh
cd apps/web
npm ci                      # locked packages; install scripts are off (.npmrc)
npm run build               # pages into public/build
export APP_KEY="base64:$(head -c 32 /dev/urandom | base64)"
export APP_URL=http://127.0.0.1:8000
cargo run --locked          # serves http://127.0.0.1:8000
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `APP_KEY` | none; the application does not start without it | Key for encrypted cookies and sessions. Generate it locally; never commit it. |
| `APP_URL` | `http://localhost:8000` | The only host name the application answers to (other `Host` headers get `400`). Set it to the address you open in the browser. |
| `APP_NAME` | `morrow-glow` | Name in page titles (the framework's own default, `Laravel`, is replaced in `src/app.rs`). |
| `CONTROL_PLANE_URL` | `http://127.0.0.1:8090` | Base URL of the Control Plane API. |
| `SERVER_HOST`, `SERVER_PORT` | `127.0.0.1`, `8000` | Listening address. Keep it on loopback: the frame has no sign-in (D007). |
| `APP_ENV`, `APP_DEBUG` | `production`, `false` | Keep `APP_DEBUG=false` outside development: it shows error details. |

Sessions are encrypted cookies; there is no database, queue or cache service.

## Components (shadcn/ui)

The UI components in `resources/js/components/ui/` come from shadcn/ui in its Base UI variant, written by its CLI and kept as written (the formatter skips them, so a later `npx shadcn add --diff` compares cleanly):

```sh
npx shadcn init -b base -p nova --no-monorepo   # once: components.json, lib/utils.ts, theme in app.css
npx shadcn add card badge button table chart    # the components the pages use (chart pins Recharts)
```

Changed after `init`, by the project's rules: the web font it adds (`@fontsource-variable/geist`, OFL-1.1) is removed, because the fonts come from `brand/` (ADR-0030); `lucide-react` is removed until a component needs icons; `shadcn` and `tw-animate-css` are dev dependencies, as in shadcn/ui's own Base UI style definition. Add further components the same way; the CLI fetches them from `ui.shadcn.com`.

## Guardrails (ADR-0017)

- Loopback only by default; `APP_URL` limits the accepted `Host` header.
- Pages load nothing from other hosts: the skeleton's web-font links are removed from `resources/views/app.html`; the fonts are our own files. Colors, fonts and the sign come from [`brand/`](../../brand/brand.css) ([design system](../../docs/design-system.md)). The Vite development server binds `127.0.0.1`.
- No telemetry: OpenTelemetry is an optional framework feature and is not compiled in (`docs/security/telemetry-inventory.md`).
- Rust dependencies: own workspace, lock file and `deny.toml` (licenses, sources, advisories; Linux and macOS targets), checked with `tools/cargo-deny.sh --manifest-path apps/web/Cargo.toml` from the repository root (pre-commit runs the offline checks). npm: `apps/web/.npmrc` turns install scripts off and pins exact versions; `tools/npm_lockfile.py` checks the lock file (registry, SHA-512 hashes, licenses, install scripts). Build tools are `devDependencies`; only the packages bundled into the pages are `dependencies`. Bundled packages may be MIT, Apache-2.0, ISC or BSD-3-Clause (founder decision 2026-12-22); the build writes their license texts to `public/build/licenses.md` (Vite `build.license`), served at `/build/licenses.md` and linked from the layout.

## Checks

```sh
cargo fmt --check && cargo clippy --all-targets --locked -- -D warnings && cargo test --locked
npm run check                                         # format, lint, type check (pre-commit: tools/web-check.sh)
python3 ../../tools/npm_lockfile.py check package-lock.json
```

The tests fake the Control Plane with the framework's HTTP client fake: its answer, an error status, invalid JSON and a failed connection.

## Provenance

Derived from the Laravel Rust application skeleton, [`laravel/rust`](https://github.com/laravel/rust) at commit `8b885b91778d23800fe3cc73508d0e48315ad3b5` (MIT; notice in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)). Kept: the application builder, the Inertia middleware, the test setup, the HTML view, the error page and the Vite configuration. Removed: database, migrations, models, authentication, events, queues, scheduled tasks, broadcasting, the API route, the welcome page and its artwork, the favicon, the web-font links, `mimalloc`, the development scripts with `nodemon` and `concurrently` (`nodemon` checks for updates online), and the agent instruction files that ship with the skeleton.
