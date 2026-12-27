# ADR-0019: Packaging: our own images, one command, one published URL

- Status: Accepted (founder, agent session 2026-12-25); this record's PR syncs it to the repository
- Date: 2026-12-25
- Deciders: founder
- Related: ADR-0001 (the Control Plane is the product boundary), ADR-0011 (local sign-in, loopback only), ADR-0017 (the web application), ADR-0018 (operations surface), D011 (repository owner and image namespace, open)

## Context

Until 2026-12-24 the Playground was assembled from 17 Compose services (8 resident, 6 one-shot jobs, 3 developer tools) and four published ports (RustFS 9000, Dagster UI 3000, Control Plane 8090, web UI 8000 started on the host). Python packages, dbt's runtime and DuckDB were installed on the host by scripts and mounted into stock `python` images. That layout came from building and testing the parts one by one; the founder asked whether a user would ever see it that way. Their direction on 2026-12-25: users see one product, started with one command (the CLI that was built for this), and the separation must earn its place.

Comparable open-source data products, from their own quick-start Compose files (fetched 2026-12-25): Supabase 11 services, DataHub quickstart 8, Apache Superset 7 (one image runs the web server, the workers and the init job), OpenMetadata 5, Dagster's `deploy_docker` example 4 (the webserver and the daemon share one Dockerfile). All of them ship their own code baked into images, start with one command, and publish one web URL; separate containers stay for separate upstream products, separate credentials and one-shot jobs. Container count is not memory: memory comes from processes (measured on 2026-12-25 during the end-to-end test: 1.85 GiB at peak, 1.4 GiB idle, of which Dagster's code server and Polaris take two thirds).

## Decision

1. **Our own images, from two Dockerfiles, built from the checkout.**
   - `morrow-glow` (`deployments/compose/control-plane/Dockerfile`): the Control Plane, the web UI and the pinned Open Ontologies, on distroless; one image, two services (`control-plane`, `web`). The demo's catalog map, metric results and ontology are inside.
   - `morrow-glow-dagster` and `morrow-glow-pipeline` (`deployments/compose/pipeline/Dockerfile`, two targets of one build), split as Dagster's own Docker and Helm deployments split them: the system image runs the daemon and the webservers and holds Dagster's packages, the workspace and the instance settings, no user code; the user-code image adds the code location's definitions, dbt, dlt, the generator and DuckDB with its extensions, and runs the code location and the developers' one-shot jobs. It is built on the system image's layers, so the split costs no second copy of the packages. Every package is installed by the existing hash-locked scripts at build time; only the landing batches are mounted.
2. **Upstream products keep their official images** (PostgreSQL, RustFS, Polaris and its admin tool), pinned by digest. A container stays separate when it holds other credentials, is another upstream product, or is a one-shot job.
3. **One command:** `morrow-glow up` (apps/cli) generates the credentials once, builds the images, writes the synthetic demo data from inside the pipeline image, starts every service and waits until each is healthy; `status`, `down` (keeps the data) and `token` complete it. Every step is safe to repeat.
4. **One published port:** the web UI, on `127.0.0.1:8000`. The Control Plane, the Dagster UI and RustFS publish no port; `compose.dev.yaml`, `compose.control-plane.dev.yaml` and `compose.dagster.dev.yaml` publish them on loopback for developers and tests, and only the developer scripts load them. The read-only Dagster UI moves to the `dagster-ui` profile.
5. **Publishing the images** to a registry is not part of this decision: it waits on D011 and the founder's release approval. Until then `up` builds them locally.

## Consequences

- First `up`: the product image compiles Open Ontologies from source (about 20 minutes); later starts take about half a minute. The pipeline image is 1.75 GB (of which the Dagster image's layers are shared), the product image 177 MB.
- The web UI runs in a container, so its bind check accepts `0.0.0.0` only with `WEB_CONTAINER=true`, as the Control Plane's `--container` does; its session key and token copy are Compose secrets written as files of its user.
- Host-side installs (`data/local/*-site`, `dbt-runtime`) are no longer needed; the tests build the pipeline image instead. The ingestion's test files are mounted into the ingest service by `demo/ingestion/tests/compose.tests-mount.yaml` for the tests only.
- The 6 one-shot jobs and the developer tools remain separate services; merging the jobs into one `init` and replacing the dbt developer containers with the A3 workspace are follow-ups.
- Not updated: `spikes/*` (records of past experiments, run against the layout of their time) and the Codespaces preview script, which still installs packages on the host (follow-up).

## Validation

- `deployments/compose/tests/one-command.sh`: `up` in a throwaway project, `status`, exactly one published binding (the web UI on 127.0.0.1), the sign-in redirect, `token`, a second `up` changes nothing, `down` keeps the volumes, `up` again.
- `deployments/compose/tests/control-plane.sh`: the whole pipeline and the web UI in Compose; without the override files only the web UI publishes a port; the web UI refuses another `Host`.
- The Dagster, dbt, ingestion and backup-restore integration tests pass on the pipeline image.
