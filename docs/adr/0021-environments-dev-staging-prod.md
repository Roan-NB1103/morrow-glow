# ADR-0021: Environments dev, staging and prod, in the services and in the application

- Status: Accepted (2026-12-27). Approved by the founder in the agent session on 2026-12-27; it changes a security boundary (catalog principals) and the storage layout, so the founder decided it before implementation
- Date: 2026-12-27
- Deciders: founder
- Related: ADR-0006 (catalog principals), ADR-0011 (sign-in; unchanged by this record), ADR-0012 (pipeline definitions edited in the GUI, change sets), ADR-0017 (web application), ADR-0018 (operations surface), ADR-0019 (one command, one published URL), `docs/architecture/sequences.md` sections 6 and 9

## Context

Adding a dataset is split into steps (founder decision 2026-12-26), and each step needs a development build that turns green before Apply. The first proposal ran that build in change-set namespaces that read production tables (dbt's `--defer`, as dbt Cloud's Slim CI does). The founder rejected reading production from development: as in software, development, staging and production are separate, and each environment's data is hidden from the others.

The founder also asked how the application keeps the environments apart, because "I thought I was in dev but I was in prod" is a common cause of incidents, and asked for the flow from access and sign-in onwards.

Established practice: Databricks separates environments by catalog (often by workspace, each with its own URL); Snowflake by database or account; dbt by target (dev, CI, prod) with code promoted through git; consoles that serve several environments show the current one on every page (AWS shows the account and region, Salesforce sandboxes a banner, Retool an environment selector with a colour). The common rules: code is promoted, data is not copied down; the current environment is always visible; production is not edited by hand.

## Decision

### Services

1. **Three catalogs in the one Polaris server:** `dev`, `staging`, `prod`. The Playground's catalog `playground` becomes `prod` (migration below). Each catalog has its own RustFS bucket (`warehouse-dev`, `warehouse-staging`, `warehouse-prod`). No service is added.
2. **Principals per environment:** `dev_writer`, `dev_reader`, `staging_writer`, `staging_reader`, `prod_writer`, `prod_reader` (today's `mg_writer` and `mg_reader` become the `prod_` pair). Each is granted on its own catalog only; no principal can list or read another environment's catalog. The Control Plane holds the six secrets and chooses the principal from the environment of the request (decision 8); the pipeline containers of an environment get only that environment's pair.
3. **Data is never copied from a higher environment to a lower one.** Each environment ingests from the source itself: `dev` a sample or a short period chosen in the change set, `staging` the same ingestion settings as `prod`. The demo's generator writes the same synthetic batches for every environment.
4. **Only code is promoted:** the dlt, dbt and Dagster definitions of a change set, as git commits.
   - **dev**: the change set's workspace. Development builds write to the change set's namespaces in `dev` (`silver_cs<id>`, `gold_cs<id>`), building the changed models and their upstream from `dev` data (no `--defer` to another environment).
   - **staging**: Apply runs a full build with every test in `staging`, with the production settings.
   - **prod**: promoted when staging is green; in Team mode after a reviewer's approval. Required in Local mode too, so that no path skips staging and the history has no gap.
5. **Dagster runs per environment:** each environment has its own job definitions bound to its catalog and principals (resource configuration per environment), and its own run history; one Dagster instance serves the three for the local demo. Separate Dagster deployments per environment are the scale-out option (ADR-0020, on hold).
6. **History is kept; scratch data is not.** The change set in the Registry keeps who did what and when in each step, every draft version, the applied diff, every development build's results (models, rows, run times, each test's result and failure count, compiled SQL, the git commit), the staging build, the promotion and the first production run. Change-set namespaces in `dev` are dropped after promotion or discard and after 7 days idle; stored failing rows (real data) after 30 days. Each table's page has a History tab; the audit screen searches across people, environments and time.

### Application

7. **Sign-in is unchanged (ADR-0011).** The environment is chosen after sign-in and never carried in the session: the session says who the user is, the URL says where they are.
8. **The environment is part of every URL and every API call.** Web: `/env/{dev|staging|prod}/catalog`, `/env/prod/pipelines/runs/{id}`, and so on. Control Plane: `/api/v1/environments/{env}/...`; a request without an environment, or with an unknown one, is refused (`400`), never defaulted. Two browser tabs on two environments therefore cannot mix: each tab's environment is its URL, and a copied link opens the same environment.
9. **After sign-in the user lands on an environment home, not inside an environment.** It shows the three environments side by side (state, last run, open change sets) and the user enters one. A link that names an environment opens it directly. The application never opens `prod` by itself: no "last environment" restore into `prod`, and the default on a fresh sign-in is the environment home.
10. **The current environment is shown on every page, without relying on colour:**
    - a full-width bar at the top with the environment's name in words (`DEV`, `STAGING`, `PRODUCTION`) and its colour (dev blue, staging amber, production red);
    - the browser tab title starts with the name (`[PROD] Catalog · morrow-glow`), and the favicon carries the colour;
    - in `prod` every screen that starts an action repeats the name next to its button ("Run in PRODUCTION").
11. **What each environment allows in the UI.** Production is never edited by hand: definitions reach it only through promotion.

    | Action | dev | staging | prod |
    |---|---|---|---|
    | Browse catalog, lineage, ontology, runs and logs | yes | yes | yes |
    | Edit definitions (change sets, steps 1–4) | yes | no | no |
    | Development builds and previews | yes | no | no |
    | Run a pipeline now, cancel a run | yes | yes | yes, with confirmation |
    | Promote | — | to prod (from the change set) | — |
    | Query editor | read and scratch tables in the change set's namespace | read only | read only, `prod_reader` |
    | Delete data, reset | change-set namespaces only | no | no |

    Editing screens do not exist under `/env/staging` and `/env/prod`: the routes are absent, not hidden.
12. **Confirmation for production actions:** a dialog that names the environment and the action and asks the user to type `prod` before a run, a cancel or an approval in production. Not used in dev, so that it does not become a reflex.
13. **Switching environments** is an explicit control in the top bar; it changes the URL and returns to that environment's version of the current page (or its home if the page does not exist there, as editing screens in prod). Unsaved drafts stay in their change set.
14. **Every audit record names the environment**, together with the user, the action and its result.
15. **Roles per environment** (ADR-0018 roles, once identities exist): a user can be `admin` in dev and `viewer` in prod. Until then, the one signed-in person of the local demo has every role, and decisions 10–12 are the safeguards.

## Flows

The flow from access to promotion is drawn in `docs/architecture/sequences.md`, section 9.

## Consequences

- No new service; three catalogs and buckets instead of one. Storage roughly triples for the demo data (landing 7.2 MB, measured 2026-12-26; Iceberg size to be measured).
- Every Control Plane route gains the environment segment: a breaking change of the API v1 paths, made before any external client exists. The web routes change the same way.
- The development build needs the change's upstream models built in `dev` too (no defer): slower than a deferred build, small for the demo's data.
- Each Apply adds one staging build (about 2 minutes estimated for the demo; today's production run takes about 1 min 45 s, measured locally).

## Alternatives

- **Change-set namespaces in the production catalog, reading production with `--defer`** (the first proposal): fastest builds, but development reads production data; rejected by the founder.
- **One application deployment per environment, each with its own URL:** the strongest separation, as with Databricks workspaces, but three web and Control Plane deployments and three published URLs on one machine, against ADR-0019 (one URL). Kept for a later multi-machine setup.
- **Environment kept in the session (a switcher that changes a server-side setting):** simple, but two tabs share one setting and a link does not say where it points: the cause of the incidents the founder named. Rejected.

## Validation (before Accepted)

- Each environment's principal is refused on the other two catalogs (list, read, write): automated test.
- A Control Plane request without an environment segment returns `400`; an editing route under `/env/prod` returns `404`.
- Two tabs on dev and prod: actions in each reach only its environment (end-to-end test).
- A change set goes dev → staging → prod with its history complete on the table's History tab.

## Amendments

### 2026-12-29: how pipeline runs start, and leaving an editor with unsaved edits

Approved by the founder in the agent session on 2026-12-29, after the measurements in `spikes/e2-run-launcher/README.md` (2026-12-28). The goal weighed: the shortest wait from a run request to its first step, with no memory held for environments nobody uses.

16. **Runs in dev start in a warm editing session; runs in staging and prod start in a new container each.**
    - Opening a pipeline editor in dev starts a code location container for that editor, holding only dev's secrets; runs started from the editor run inside it (as Dagster+'s non-isolated runs). It stops when its lease lapses or after an idle limit.
    - One session per user, browser (user agent) and pipeline: every tab of that key reaches the same container, the same draft and the same run. A second tab never starts a second container, keeps a second draft or starts a second run: an edit carries the draft version it was made on and a stale one is refused; a run request for the draft version already running returns that run; concurrent starts for one key make one container. The draft is one per user and pipeline, shared across browsers: a second browser of the same user gets its own session container on the same draft, and a run request for a draft version already running returns that run, whichever browser asked (approved 2026-12-29).
    - Liveness is a lease, not page events: one tab per browser holds a Web Lock for the key and renews the lease, the others follow it and take over when it closes. The lease outlasts a minute without renewal, because Chrome checks the timers of a page hidden for 5 minutes only once a minute. A close sends a release as a hint only.
    - Staging and prod runs, started by schedules, promotions and the run buttons, each start a new container of the pipeline image with only that environment's secrets, removed when the run ends (Dagster's `DockerRunLauncher`; `K8sRunLauncher` on Kubernetes later, ADR-0020).
    - Measured on 2026-12-28: queued to run start 6.5 to 7.5 s in a warm session with the queue checked every second, 14.2 to 15.3 s with a container per run, 7.4 to 10.5 s today; a session is usable 21.2 s (median) after it starts.
    - **Access to the Docker API through a filter of our own** (approved 2026-12-29). The daemon and the session starter never get the Docker socket itself: whoever can create a container through it can mount the host's `/` or run privileged, which is root on the host, and a filter on paths and methods (the usual socket proxy) does not see that, because it is in the request body. The filter reads each request and lets through only what the launchers need: create, start, inspect, wait, stop and remove, a create only with the pipeline image, the environment's own volumes and secret files, a non-root user, no privilege, no added capability, no host network and the run label; never an image pull (images stay local). Its allowlist is the same contract a Kubernetes namespace and its RBAC take over later (ADR-0020). Automated tests show that a create outside it, a host mount and a pull are refused. The filter also confines what runs inside the container (approved 2026-12-29): a create is refused unless it asks for a read-only root file system, `noexec,nosuid` on every tmpfs, the environment's own network only, and a memory and a process limit within the policy's. An allowlist of programs is not used: pipeline code may be Python (ADR-0012), so allowing the interpreter allows any program it can express; the container's reach is limited instead, as sandboxes of hosted platforms do (Snowpark runs user Python in a sandbox without network unless an integration allows it; Snowflake documentation, checked 2026-12-29). Known limits: `noexec` stops running a written file as a program, not reading it into the interpreter; writable named volumes cannot take `noexec` in a bind, and a local volume created with `o=bind,noexec` stays executable (measured 2026-12-29, `crates/docker-gate/tests/docker/run.sh`: the kernel ignores `noexec` on a first bind mount). A stronger sandbox runtime (gVisor) needs an install on the host and stays an option for later. The rules are in `crates/docker-gate`.
    - **Run containers keep nothing on writable volumes** (approved 2026-12-29, after the measurement above): Dagster's instance storage (runs, event logs, schedules) moves from SQLite files on the `dagster-data` volume to PostgreSQL, in the stack's `postgres` service (database and role `dagster`, the password from its own secret file). Run history kept in SQLite before the change is not migrated. Run logs (compute logs) and local artifacts stay on the volume until their destination is decided.
    - **License LGPL-3.0-or-later accepted for `psycopg2-binary`** (approved 2026-12-29), which `dagster-postgres` requires: LGPL with an exception for linking with OpenSSL, reaching only psycopg2, not the code that imports it. The wheel bundles libpq and its libraries (OpenSSL, Kerberos, OpenLDAP, Cyrus SASL, PCRE, libselinux, keyutils); before an image that contains them is published (D011), their licenses are checked one by one, and the image carries the license texts and an offer of psycopg2's source (`docs/dependencies/inventory.toml`).
    - **License CNRI-Python accepted** (approved 2026-12-29) for `regex`, which `dagster-docker` needs through `docker-image-py` (`regex` is `Apache-2.0 AND CNRI-Python`). Permissive: copy, change and redistribute, keeping the license text and marking any change; governed by Virginia law; no use of CNRI's marks (SPDX, checked 2026-12-29). The same agreement is already in the Python interpreter of every pipeline image (`LICENSE.txt` of Python 3.13 includes "CNRI LICENSE AGREEMENT FOR PYTHON 1.6.1", read 2026-12-29). The implementing PR adds it to `docs/dependencies/inventory.toml` and keeps `regex`'s license file in the image.
17. **Leaving any editing screen with unsaved edits asks first.** When the browser's close control, `Ctrl+W` or a reload would discard edits not yet saved to the change set, the page asks the browser for its leave-page confirmation (`beforeunload` with `preventDefault()`, added only while such edits exist). Browsers show their own generic text, which the page cannot change, and mobile browsers do not show it reliably (MDN, checked 2026-12-29). Moving to another screen inside the application with such edits asks the same question in the application's own dialog, before the navigation happens (approved 2026-12-29). Every editing screen uses the same rule.

### 2026-12-30: two routes without an environment

Proposed by the agent; the founder accepts it by merging the pull request that adds this section. Decision 8 puts the environment into every API call. This changes it for two routes: `GET /api/v1/health` (the container's health check) and `GET /api/v1/openapi.json` (the contract) return no environment's data and keep their paths; every other route follows decision 8.

## Migration

Rename `playground` to `prod` and `mg_writer`/`mg_reader` to the `prod_` pair in the bootstrap, the Compose files, the secrets file (new keys added by `init-secrets.sh`, existing values kept) and the tests; create `dev` and `staging` with their buckets and principals; move the web and API routes under the environment segment. An existing installation is migrated by `morrow-glow up`: the bootstrap creates what is missing. Polaris has no catalog rename, so `prod` is a new catalog; the demo's data is synthetic and deterministic, so the first run after the upgrade reloads `prod` from the landing batches (about 1 min 45 s, measured), and `playground` is dropped only after that run is green. A real deployment with data that cannot be reloaded would register the existing tables in the new catalog instead (Iceberg `registerTable`); that path is designed when such a deployment exists.

## Implementation

- **Catalogs, buckets and principals (2026-12-28).** `config/defaults.env` lists the environments (`MG_ENVIRONMENT_NAMES=dev,staging,prod`; a new kind `NAMES` in the defaults tools). `init-secrets.sh` adds the six principals' secrets to an existing secrets file. The lakehouse bootstrap creates, per environment, the bucket `warehouse-<env>`, the catalog `<env>` (`s3://warehouse-<env>/<env>`), the catalog roles `writer` and `reader` in it, and the principal roles and principals `<env>_writer` and `<env>_reader`. It stops (drift) when a principal role holds a catalog role in another catalog. `playground` and `mg_writer`/`mg_reader` stay until the pipelines write to `prod` (the migration above). Backup and restore list the tables of every catalog: a restore removes the objects of tables it does not list. An archive made before this change restores: the restore adds the secrets it lacks (`init-secrets.sh`, existing values kept), the bootstrap then creates the new catalogs, and only the archive's catalogs are checked against the restored files. The smoke test checks validation item 1: each environment's principals are refused list, read and write on the other catalogs, `playground` included. Not yet: the pipelines, the Control Plane and the web UI per environment. Every principal still writes through the one RustFS root key, so storage itself does not separate the environments until the per-environment storage identities of TM-E6.
