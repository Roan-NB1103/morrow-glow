# Sequences

> How the components of [components](components.md) work together, as Mermaid sequence diagrams. Sections 1–5 are implemented; sections 6–8 are **planned** (founder, 2026-12-26) and describe the intended behaviour, not code.
> Each implemented step names the function or file that does it, so that it can be read in the code.

## 1. Start: `morrow-glow up` (implemented)

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#dbe8f7", "primaryBorderColor": "#2f5f98", "primaryTextColor": "#0f2440", "lineColor": "#4a6a92", "clusterBkg": "#f5f8fc", "clusterBorder": "#b7cbe3", "actorBkg": "#dbe8f7", "actorBorder": "#2f5f98", "actorTextColor": "#0f2440", "actorLineColor": "#9fb9da", "signalColor": "#2f4f78", "signalTextColor": "#0f2440", "noteBkgColor": "#eef4fb", "noteBorderColor": "#9fb9da", "noteTextColor": "#0f2440", "activationBkgColor": "#c4d9f1", "labelBoxBkgColor": "#dbe8f7", "labelBoxBorderColor": "#2f5f98", "loopTextColor": "#0f2440", "edgeLabelBackground": "#ffffff"}, "sequence": {"wrap": true, "width": 150, "actorMargin": 24, "noteMargin": 8}}}%%
sequenceDiagram
  autonumber
  actor U as User
  participant CLI as morrow-glow (apps/cli/src/stack.rs)
  participant S as deployments/compose/scripts
  participant G as generate.py (docker run, pipeline image)
  participant D as Docker Compose
  U->>CLI: morrow-glow up
  CLI->>U: first time: what to install? (features.rs)
  CLI->>S: init-secrets.sh (generate once, then keep)
  CLI->>S: images.sh (build 3 images, only what changed)
  CLI->>G: generate (existing files verified, not rewritten)
  G-->>CLI: data/local/landing/<date>/ with manifest and SHA-256
  CLI->>D: up -d --no-build --wait (profiles dagster, control-plane)
  D->>D: one-shot jobs: secrets copy, volume owners, Polaris DB, realm,<br/>bucket, catalog, principals, tables
  D->>D: long-running: postgres, rustfs, polaris, dagster-code,<br/>daemon, webserver-ops, control-plane, web
  D-->>CLI: every service healthy (or timeout → non-zero exit)
  CLI-)S: images.sh ontology, in the background (install.rs)
  CLI-->>U: http://127.0.0.1:8000 and how to sign in
  S-)D: the engine as a file; the Control Plane uses it at once
```

Each step is safe to repeat: credentials and data are kept, images rebuild from cache. In a codespace, `.devcontainer/preview.sh setup` builds the command and `start` runs `up` once, then queues the first pipeline run (fixed 2026-12-26: two `up` in a row replaced the containers under a running run).

## 2. Sign in (implemented)

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#dbe8f7", "primaryBorderColor": "#2f5f98", "primaryTextColor": "#0f2440", "lineColor": "#4a6a92", "clusterBkg": "#f5f8fc", "clusterBorder": "#b7cbe3", "actorBkg": "#dbe8f7", "actorBorder": "#2f5f98", "actorTextColor": "#0f2440", "actorLineColor": "#9fb9da", "signalColor": "#2f4f78", "signalTextColor": "#0f2440", "noteBkgColor": "#eef4fb", "noteBorderColor": "#9fb9da", "noteTextColor": "#0f2440", "activationBkgColor": "#c4d9f1", "labelBoxBkgColor": "#dbe8f7", "labelBoxBorderColor": "#2f5f98", "loopTextColor": "#0f2440", "edgeLabelBackground": "#ffffff"}, "sequence": {"wrap": true, "width": 150, "actorMargin": 24, "noteMargin": 8}}}%%
sequenceDiagram
  autonumber
  actor U as User
  participant B as Browser
  participant W as web (apps/web)
  participant T as token file (volume, 0400)
  U->>U: morrow-glow token (prints the per-install token)
  B->>W: GET /sign-in
  W->>W: sign_in.rs: Host is loopback or a served host? else 400
  W-->>B: form + XSRF-TOKEN cookie
  B->>W: POST /sign-in (token, XSRF header)
  W->>T: token.rs: read the file (on each use, so rotation needs no restart)
  W->>W: session.rs: compare, on match regenerate the session
  W-->>B: 302 /overview + session cookie (HttpOnly, SameSite=Strict, Secure on https)
```

The browser never holds the token after sign-in, only the session cookie. The web UI's server sends the same token to the Control Plane as a bearer token (diagram 3).

## 3. Show a screen: Catalog as the example (implemented)

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#dbe8f7", "primaryBorderColor": "#2f5f98", "primaryTextColor": "#0f2440", "lineColor": "#4a6a92", "clusterBkg": "#f5f8fc", "clusterBorder": "#b7cbe3", "actorBkg": "#dbe8f7", "actorBorder": "#2f5f98", "actorTextColor": "#0f2440", "actorLineColor": "#9fb9da", "signalColor": "#2f4f78", "signalTextColor": "#0f2440", "noteBkgColor": "#eef4fb", "noteBorderColor": "#9fb9da", "noteTextColor": "#0f2440", "activationBkgColor": "#c4d9f1", "labelBoxBkgColor": "#dbe8f7", "labelBoxBorderColor": "#2f5f98", "loopTextColor": "#0f2440", "edgeLabelBackground": "#ffffff"}, "sequence": {"wrap": true, "width": 150, "actorMargin": 24, "noteMargin": 8}}}%%
sequenceDiagram
  autonumber
  participant B as Browser
  participant W as web: handlers/catalog.rs
  participant CP as control-plane: lib.rs → catalog.rs
  participant ST as store.rs (snapshot)
  participant V as volumes dbt-runs, dlt-runs (read-only)
  B->>W: GET /catalog (session cookie)
  W->>CP: GET /api/v1/catalog (Authorization: Bearer token, Host: control-plane)
  CP->>CP: Host guard (--allowed-host), token guard
  CP->>ST: newest snapshot
  ST->>V: connectors/dbt, connectors/dlt read run artifacts<br/>(bounded, strict JSON, schema version checked)
  ST-->>CP: resources and relations with provenance
  CP-->>W: JSON (tables, layers, columns, tests, depends_on edges)
  W-->>B: Inertia page Catalog.tsx
  Note over W,B: Control Plane unreachable or error → the page shows<br/>ControlPlaneError with the cause (control_plane.rs), HTTP 200
```

Overview, Lineage, Metrics and Ontology follow the same path with their own route (table in [components](components.md#control-plane-cratescontrol-plane-rust-axum)).

## 4. Run a pipeline from the screen (implemented)

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#dbe8f7", "primaryBorderColor": "#2f5f98", "primaryTextColor": "#0f2440", "lineColor": "#4a6a92", "clusterBkg": "#f5f8fc", "clusterBorder": "#b7cbe3", "actorBkg": "#dbe8f7", "actorBorder": "#2f5f98", "actorTextColor": "#0f2440", "actorLineColor": "#9fb9da", "signalColor": "#2f4f78", "signalTextColor": "#0f2440", "noteBkgColor": "#eef4fb", "noteBorderColor": "#9fb9da", "noteTextColor": "#0f2440", "activationBkgColor": "#c4d9f1", "labelBoxBkgColor": "#dbe8f7", "labelBoxBorderColor": "#2f5f98", "loopTextColor": "#0f2440", "edgeLabelBackground": "#ffffff"}, "sequence": {"wrap": true, "width": 150, "actorMargin": 24, "noteMargin": 8}}}%%
sequenceDiagram
  autonumber
  actor U as User
  participant W as web: handlers/pipelines.rs
  participant CP as control-plane: runs.rs
  participant OPS as dagster-webserver-ops (GraphQL, internal)
  participant DM as dagster-daemon
  participant CODE as dagster-code (gRPC)
  participant WK as run worker (subprocesses)
  participant L as Polaris + RustFS
  U->>W: Run now (retail_daily)
  W->>CP: POST /api/v1/runs {job, idempotency key}
  CP->>OPS: query runsOrError(tag = key): already launched? → return it
  CP->>OPS: mutation launchRun(retail_daily, tags trigger=ui, key)
  OPS-->>CP: run ID, status QUEUED
  CP-->>W: the run (ID, status) → flash link to /pipelines/runs/{id}
  DM->>DM: QueuedRunCoordinator (1 run at a time)
  DM->>CODE: launch run (DefaultRunLauncher)
  CODE->>WK: start run worker, multiprocess executor
  WK->>WK: step bronze_ingestion: ingest.py sync (dlt)
  WK->>L: append new landing files to Bronze Iceberg tables (mg_writer)
  WK->>WK: write dlt run report to dlt-runs volume
  WK->>WK: step mg_retail: dbt build (Silver, Gold, every test as asset check)
  WK->>L: write Silver and Gold tables
  WK->>WK: write dbt target to dbt-runs volume
  loop every 3 s while the page is open
    W->>CP: GET /api/v1/runs/{id}, /events, /output
    CP->>OPS: runOrError, logs
  end
  Note over DM: run monitoring fails a run whose worker is gone after at most<br/>30 min (max_runtime_seconds), retries up to 2 from the failed asset
```

Cancel: `POST /api/v1/runs/{id}/cancel` → `terminateRun`. A schedule enters the same queue through the daemon, without the Control Plane; `retail_daily_schedule` is stopped until v1.0.0.

## 5. Ontology screen (implemented, B1 in progress)

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#dbe8f7", "primaryBorderColor": "#2f5f98", "primaryTextColor": "#0f2440", "lineColor": "#4a6a92", "clusterBkg": "#f5f8fc", "clusterBorder": "#b7cbe3", "actorBkg": "#dbe8f7", "actorBorder": "#2f5f98", "actorTextColor": "#0f2440", "actorLineColor": "#9fb9da", "signalColor": "#2f4f78", "signalTextColor": "#0f2440", "noteBkgColor": "#eef4fb", "noteBorderColor": "#9fb9da", "noteTextColor": "#0f2440", "activationBkgColor": "#c4d9f1", "labelBoxBkgColor": "#dbe8f7", "labelBoxBorderColor": "#2f5f98", "loopTextColor": "#0f2440", "edgeLabelBackground": "#ffffff"}, "sequence": {"wrap": true, "width": 150, "actorMargin": 24, "noteMargin": 8}}}%%
sequenceDiagram
  autonumber
  participant W as web: handlers/ontology.rs
  participant CP as control-plane: ontology.rs
  participant OO as open-ontologies (child process, stdio)
  participant ST as store.rs (newest dbt run)
  W->>CP: GET /api/v1/ontology
  alt cached and ontology file and engine unchanged
    CP-->>CP: cached answer
  else
    CP->>OO: spawn: empty environment, fresh data dir, time limit,<br/>--tools-allow onto_load,…,onto_shacl
    CP->>OO: onto_load(retail.ttl inline)
    CP->>OO: onto_stats, onto_query (fixed SPARQL: header, classes, properties)
    CP->>OO: onto_lint, onto_enforce(generic), onto_shacl(shapes.ttl inline)
    CP->>OO: onto_reason (OWL 2 RL) then onto_query for inferred edges
    OO-->>CP: results, child killed
  end
  CP->>ST: check: every class's Gold table and property's column<br/>exists in the newest dbt run?
  CP-->>W: classes, properties, edges (asserted/inferred), findings, mapping state
  W-->>W: Ontology.tsx + OntologyGraph.tsx (d3-force on SVG)
```

## 6. Add a new dataset and pipeline, step by step (planned: A3, A5; ADR-0012)

Founder decision 2026-12-26: adding a dataset must not require finishing dlt, dbt and Dagster in one go. It is split into steps; **each step is applied on its own and is useful on its own**, and each step shows what the earlier steps registered (tables, columns and types, sample rows, test results, lineage) next to the form or editor, so the user does not have to look it up as in an IDE with code alone.

| Step | What the user does | What the step shows from earlier steps | Result after Apply | Usable already |
|---|---|---|---|---|
| 1. Ingest (dlt → Bronze) | source and connection; tables; capture mode and key; a test load of a sample into a development namespace | the source's inferred schema, sample rows, the test load's result | Bronze tables, registered in the Registry with their schema and provenance columns | Catalog, lineage, query editor on Bronze |
| 2. Model (dbt → Silver, Gold) | choose Bronze or Silver tables to build on; a model from a template (current state, SCD2 history, fact, dimension) or SQL; tests; materialization; **development build** until green | registered tables with columns, types, samples and tests; `ref`/`source` completion from the Registry; compiled SQL; the lineage the model adds; the development build's result | dbt models and tests in the project, Apply only when the development build is green | the models build in the next run; tests show as asset checks |
| 3. Orchestrate (Dagster) | schedule or trigger, partitions, retries, which checks block | the assets Dagster derives from steps 1 and 2 (dagster-dbt makes one asset per model; nothing to code); the definitions load check | a job and its schedule | scheduled runs |
| 4. Meaning (ontology, optional) | map tables and columns to ontology classes and properties; suggestions from names and types | Gold tables and columns, existing classes | mappings, checked like the demo's (`mg:table`, column annotations) | the Ontology screen links class → data |

**Development build (step 2; the same idea in steps 1 and 3).** The user makes a model green before Apply, not in the next production run, as in the dbt Cloud IDE ("Build" and "Preview"):

1. **Compile** when the user saves (Save button or Ctrl+S; the draft itself is kept automatically) and before every Preview or Build: `dbt parse` and `dbt compile` for the change set's project copy; errors are shown on the line. While typing, only checks that need no dbt run are made in the browser: `ref`/`source` names and columns against the Registry.
2. **Preview**: the compiled SELECT with a row limit, as the read-only identity, with the column types; no table is written.
3. **Build in development**: `dbt build --select +<changed models>+` with target `dev`, in the `dev` catalog: it writes to the change set's namespaces (`silver_cs<id>`, `gold_cs<id>`) and builds the changed models together with their upstream from `dev` data. Development never reads `staging` or `prod` (ADR-0021). The demo's `rebuild.sh` already builds into suffixed namespaces this way.
4. **Result**: per model: rows written, run time; per test: pass, warn or fail, and for a failure its failing rows (`--store-failures`, in the change set's namespace) next to the test's SQL; a column diff against the model's current definition when it already exists.
5. **Apply** is enabled when the last development build of the current draft is green (warnings shown, accepted explicitly). The change set's namespaces are dropped after Apply or Discard, and after 7 days idle.

The development build runs as a one-shot container of the pipeline image (the same dbt, DuckDB and extensions as production), started by the Control Plane with the `dev` principals only, not through a production job. After Apply, the change is built and tested in `staging`, then promoted to `prod` (ADR-0021). Step 1's test load writes to a `bronze_cs<id>` namespace in `dev`; step 3 checks that the Dagster definitions load (`dg check defs`) before Apply. To verify when built: `--store-failures` in the pinned dbt-oss 2.0.15. The change set keeps every step's history after its namespaces are dropped (ADR-0021, decision 6).

Every step is a change set: draft, checks, diff, Apply; a draft can be left and resumed. Local mode: one person on one device, no approval step; Team mode adds review and approval (ADR-0012, ADR-0011). The metadata of the new tables (schema, lineage, runs, tests) is generated by the product from these registrations and from dbt and dlt run records (ADR-0014); the user does not write it by hand.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#dbe8f7", "primaryBorderColor": "#2f5f98", "primaryTextColor": "#0f2440", "lineColor": "#4a6a92", "clusterBkg": "#f5f8fc", "clusterBorder": "#b7cbe3", "actorBkg": "#dbe8f7", "actorBorder": "#2f5f98", "actorTextColor": "#0f2440", "actorLineColor": "#9fb9da", "signalColor": "#2f4f78", "signalTextColor": "#0f2440", "noteBkgColor": "#eef4fb", "noteBorderColor": "#9fb9da", "noteTextColor": "#0f2440", "activationBkgColor": "#c4d9f1", "labelBoxBkgColor": "#dbe8f7", "labelBoxBorderColor": "#2f5f98", "loopTextColor": "#0f2440", "edgeLabelBackground": "#ffffff"}, "sequence": {"wrap": true, "width": 150, "actorMargin": 24, "noteMargin": 8}}}%%
sequenceDiagram
  autonumber
  actor U as User
  participant W as web (editing screens)
  participant CP as Control Plane (write API)
  participant R as Registry (PostgreSQL)
  participant P as pipeline repository (files: dlt, dbt, Dagster)
  participant OPS as Dagster (webserver-ops)
  participant D as development runner (pipeline image)
  Note over U,D: Step 1, ingest
  U->>W: source, connection, tables, capture mode and key
  W->>CP: change set (draft)
  CP->>D: test load of a sample into bronze_cs<id>
  D-->>W: inferred schema, sample rows, load result
  U->>W: Apply
  CP->>P: write the dlt configuration (one commit)
  CP->>OPS: reload, launchRun (first load)
  CP->>R: register the Bronze tables (schema, provenance)
  Note over U,D: Step 2, model (any time later)
  W->>CP: list registered tables
  CP->>R: tables, columns, samples, test results
  CP-->>W: shown beside the model form and SQL editor
  U->>W: model from a template or SQL, tests, materialization
  CP->>CP: dbt parse and compile on Save
  CP-->>W: compiled SQL, errors on the line, added lineage
  loop until green
    U->>W: Preview or Build in development
    CP->>D: dbt build --select +changed+ --target dev (dev catalog only)
    D-->>CP: rows, run times, test results, failing rows
    CP-->>W: results beside the model
    U->>W: fix the model or its tests
  end
  U->>W: Apply (enabled when the last build is green)
  CP->>P: write the dbt model and its YAML (one commit)
  CP->>OPS: reload (the new assets appear)
  CP->>D: drop silver_cs<id>, gold_cs<id>
```

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#dbe8f7", "primaryBorderColor": "#2f5f98", "primaryTextColor": "#0f2440", "lineColor": "#4a6a92", "clusterBkg": "#f5f8fc", "clusterBorder": "#b7cbe3", "actorBkg": "#dbe8f7", "actorBorder": "#2f5f98", "actorTextColor": "#0f2440", "actorLineColor": "#9fb9da", "signalColor": "#2f4f78", "signalTextColor": "#0f2440", "noteBkgColor": "#eef4fb", "noteBorderColor": "#9fb9da", "noteTextColor": "#0f2440", "activationBkgColor": "#c4d9f1", "labelBoxBkgColor": "#dbe8f7", "labelBoxBorderColor": "#2f5f98", "loopTextColor": "#0f2440", "edgeLabelBackground": "#ffffff"}, "sequence": {"wrap": true, "width": 150, "actorMargin": 24, "noteMargin": 8}}}%%
sequenceDiagram
  autonumber
  actor U as User
  participant W as web (editing screens)
  participant CP as Control Plane (write API)
  participant R as Registry (PostgreSQL)
  participant P as pipeline repository (files: dlt, dbt, Dagster)
  Note over U,P: Step 3, orchestrate
  U->>W: schedule, partitions, retries, blocking checks
  CP->>P: write the job and schedule, reload
  Note over U,P: Step 4, meaning (optional)
  U->>W: map Gold tables and columns to classes and properties
  CP->>CP: mapping check against the newest dbt run
  CP->>R: store the mappings
```

## 7. Change an existing dataset (planned: A3)

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#dbe8f7", "primaryBorderColor": "#2f5f98", "primaryTextColor": "#0f2440", "lineColor": "#4a6a92", "clusterBkg": "#f5f8fc", "clusterBorder": "#b7cbe3", "actorBkg": "#dbe8f7", "actorBorder": "#2f5f98", "actorTextColor": "#0f2440", "actorLineColor": "#9fb9da", "signalColor": "#2f4f78", "signalTextColor": "#0f2440", "noteBkgColor": "#eef4fb", "noteBorderColor": "#9fb9da", "noteTextColor": "#0f2440", "activationBkgColor": "#c4d9f1", "labelBoxBkgColor": "#dbe8f7", "labelBoxBorderColor": "#2f5f98", "loopTextColor": "#0f2440", "edgeLabelBackground": "#ffffff"}, "sequence": {"wrap": true, "width": 150, "actorMargin": 24, "noteMargin": 8}}}%%
sequenceDiagram
  autonumber
  actor U as User
  participant W as web
  participant CP as Control Plane
  participant R as Registry
  participant P as pipeline repository
  participant OPS as Dagster
  U->>W: open a dataset (from catalog, lineage or an ontology class)
  W->>CP: GET downstream lineage (tables, columns, tests, metrics, ontology mappings)
  U->>W: edit: add a column · change a type · change model SQL · change capture mode
  W->>CP: POST change set
  CP->>CP: classify: additive · breaking (type narrowing, drop, rename) ·<br/>capture-mode switch (needs a full load, ADR-0016)
  CP-->>W: impact list: affected models, tests, metrics, ontology mappings
  alt breaking or capture-mode switch
    W-->>U: confirm full rebuild / re-baseline of the affected tables
  end
  U->>W: Apply
  CP->>P: commit the files
  CP->>OPS: reload, launch run for the affected assets only
  CP->>R: change set applied
```

## 8. Query editor and saved queries (planned: A5)

Needs the registry for saved queries; the query runs with a read-only storage identity (decision 3 of 2026-12-24).

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#dbe8f7", "primaryBorderColor": "#2f5f98", "primaryTextColor": "#0f2440", "lineColor": "#4a6a92", "clusterBkg": "#f5f8fc", "clusterBorder": "#b7cbe3", "actorBkg": "#dbe8f7", "actorBorder": "#2f5f98", "actorTextColor": "#0f2440", "actorLineColor": "#9fb9da", "signalColor": "#2f4f78", "signalTextColor": "#0f2440", "noteBkgColor": "#eef4fb", "noteBorderColor": "#9fb9da", "noteTextColor": "#0f2440", "activationBkgColor": "#c4d9f1", "labelBoxBkgColor": "#dbe8f7", "labelBoxBorderColor": "#2f5f98", "loopTextColor": "#0f2440", "edgeLabelBackground": "#ffffff"}, "sequence": {"wrap": true, "width": 150, "actorMargin": 24, "noteMargin": 8}}}%%
sequenceDiagram
  autonumber
  actor U as User
  participant W as web (query editor)
  participant CP as Control Plane
  participant R as Registry (saved queries)
  participant DB as DuckDB session (read-only identity, sandboxed)
  participant L as Polaris + RustFS
  U->>W: choose a dataset (e.g. gold.fct_order_items)
  W->>CP: GET template for the dataset
  CP->>CP: dbt compiled SQL of the model (dbt-runs volume)
  CP->>CP: convert to DuckDB SQL over the Iceberg table (catalogs.yml mapping)
  CP-->>W: compiled SQL · DuckDB SQL · lineage of the dataset
  U->>W: run as is, or edit
  W->>CP: POST query (bounded rows and time)
  CP->>DB: execute: external access off, configuration locked,<br/>pre-fetched extensions only
  DB->>L: read Iceberg (mg_reader / read-only RustFS key)
  DB-->>CP: rows (capped)
  CP-->>W: result table
  U->>W: save as favourite "Daily revenue by store"
  W->>CP: POST /saved-queries {name, sql, dataset, owner}
  CP->>R: insert (edit = PUT, delete = DELETE, owner only in Local mode)
```

## 9. Environments in the application: from access to promotion (planned: ADR-0021)

The session says who the user is; the URL says which environment they are in. Sign-in itself is unchanged (ADR-0011).

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#dbe8f7", "primaryBorderColor": "#2f5f98", "primaryTextColor": "#0f2440", "lineColor": "#4a6a92", "clusterBkg": "#f5f8fc", "clusterBorder": "#b7cbe3", "actorBkg": "#dbe8f7", "actorBorder": "#2f5f98", "actorTextColor": "#0f2440", "actorLineColor": "#9fb9da", "signalColor": "#2f4f78", "signalTextColor": "#0f2440", "noteBkgColor": "#eef4fb", "noteBorderColor": "#9fb9da", "noteTextColor": "#0f2440", "activationBkgColor": "#c4d9f1", "labelBoxBkgColor": "#dbe8f7", "labelBoxBorderColor": "#2f5f98", "loopTextColor": "#0f2440", "edgeLabelBackground": "#ffffff"}, "sequence": {"wrap": true, "width": 150, "actorMargin": 24, "noteMargin": 8}}}%%
flowchart TB
  classDef step fill:#dbe8f7,stroke:#2f5f98,color:#0f2440
  classDef dev fill:#2f6db5,stroke:#1d4a80,color:#ffffff
  classDef stg fill:#f2c14e,stroke:#9a6b00,color:#1f1300
  classDef prod fill:#c0392b,stroke:#7b1d14,color:#ffffff
  classDef stop fill:#eceef1,stroke:#9aa3ae,color:#1f2933

  open["Open the one published URL"]:::step --> signed{Signed in?}
  signed -- no --> signin["Sign-in (unchanged)"]:::step --> home
  signed -- yes, URL names an environment --> envurl{"Environment in URL<br/>dev · staging · prod"}
  signed -- yes, no environment --> home["Environment home<br/>three environments side by side:<br/>state, last run, open change sets"]:::step
  home -- user enters one --> envurl
  envurl -- unknown or missing --> refuse["400, back to the home"]:::stop
  envurl -- dev --> d["DEV bar, blue<br/>browse, edit change sets,<br/>development builds, run"]:::dev
  envurl -- staging --> s["STAGING bar, amber<br/>browse, run, promote to prod"]:::stg
  envurl -- prod --> p["PRODUCTION bar, red<br/>browse; run, cancel, approve<br/>only after typing prod"]:::prod
  d -- Apply a green change set --> sb["staging build:<br/>full build and every test"]:::stg
  sb -- green --> pr["Promote<br/>Team mode: reviewer approves"]:::stg
  pr --> pp["prod run of the promoted code"]:::prod
  sb -- red --> d
  p -. editing routes do not exist .-> x["404"]:::stop
```

What each request carries:

| Layer | Carries the environment as | Refuses |
|---|---|---|
| Browser | the URL path `/env/{env}/...`; the top bar, the tab title `[PROD] ...` and the favicon show it | — |
| Web application | the route parameter; it calls the Control Plane with the same environment | routes that do not exist in that environment (editing under staging and prod): `404` |
| Control Plane | the path `/api/v1/environments/{env}/...`; it picks that environment's catalog principal and Dagster job, and writes the environment into the audit record | a missing or unknown environment: `400`; an action the environment does not allow: `403` |
| Polaris | the principal: `dev_*`, `staging_*` or `prod_*` | any other environment's catalog: not visible |
