# 2026-12-25: one product, one command, one URL

Branch `claude/one-command-start`, stacked on `claude/a4-runs` (it needs the Runs work and its second Dagster webserver). Pull request: to be opened as a draft when the stack below it is reviewed.

## Founder decisions (agent session, 2026-12-25)

- Asked how many containers the Playground runs and why each is separate, the founder asked whether that is normal for data platform products and pointed out that the per-service images came from the agent's development environment, not from what users need; judge from the users' side, not by memory use.
- The agent proposed: users see one product; our own code baked into our images; one command, `morrow-glow up`; only the web UI's URL published; upstream products keep their official images. The founder answered: "of course do that; that is what the CLI was built for." The packaging and the one-command start therefore came before A3 (dbt editing), and A3's workspace becomes a role of the pipeline image.
- Recorded in ADR-0019 (accepted) and in an amendment of ADR-0018.

## What changed

- Images (`deployments/compose/scripts/images.sh`): `morrow-glow` (Control Plane, web UI, Open Ontologies), `morrow-glow-dagster` (Dagster's daemon and webservers, no user code) and `morrow-glow-pipeline` (code location, dbt, dlt, generator, DuckDB). Packages are checked against the same hashes as before, at build time; nothing is installed on the host or mounted but the landing batches.
- Compose: the web UI is a service (non-root, read-only root file system, no capabilities) and the only published port, `127.0.0.1:8000`. The Control Plane, the Dagster UI and RustFS's S3 port are published only by the developers' override files (`compose.dev.yaml`, `compose.control-plane.dev.yaml`, `compose.dagster.dev.yaml`).
- CLI: `morrow-glow up`, `status`, `down`, `token` (apps/cli/README.md).
- Tests build the images instead of installing packages on the host.

## Evidence (Linux amd64, Docker Engine 29.9.3, Compose v5.7.1)

- `deployments/compose/tests/one-command.sh`: all checks pass; `up` about 33 s with cached images.
- `deployments/compose/tests/control-plane.sh`: 37 ok, 0 not ok (after the Dagster image split).
- Ingestion integration 120 ok, dbt integration 254 ok, backup and restore 31 ok, CLI 59 unit and command tests, Control Plane 41 tests.
- Dagster integration: first 213 ok, 2 not ok: with one image the daemon and the webserver held the definitions and the dbt project, which the test forbids; after the system image split, 215 ok, 0 not ok.
- Image sizes: `morrow-glow` 177 MB, `morrow-glow-dagster` 942 MB, `morrow-glow-pipeline` 1.75 GB (the Dagster image's layers shared).

- Found while measuring memory: after `morrow-glow up` on a clean checkout, the first pipeline run failed (`PermissionError` on `/data/landing/_manifests/*.json`): the generator wrote its batches with mode 0600 (`tempfile.mkstemp`), and the pipeline reads them as another user. The tests had not caught it because they generate their data otherwise. Fixed: batches are written 0644 (synthetic, public), with a unit test; the run then succeeded (full load 105 s).

- Codespaces (2026-12-26): `preview.sh` now builds the `morrow-glow` command (static binary, `control-plane/Dockerfile` target `cli`) and runs `morrow-glow up`; only port 8000 is forwarded. Measured on 2 cores and 8 GB from an empty cache: Dagster image 1 min 49 s, pipeline image 26 s, product image 29 min, builder memory at the 8 GB limit (page cache included). `setup` end to end here: 1,051 s, first run queued. Through an HTTPS front with the forwarding host name: sign-in, overview, pipelines, catalog and ontology answer 200 (but with the error card, see below).
- Found on the way: in the container the framework's `TrustHosts` trusted only `APP_URL`'s host, so `http://localhost:8000` answered 400 (the web tests run in the `testing` environment, where it checks nothing). It now gets the same served-hosts list as the web UI's own check (`served_hosts`, with a unit test).

- Found on 2026-12-26 while preparing the codespace preview: with the web UI in Compose (1a7f023) it calls the Control Plane by its service name, which the Control Plane's Host check did not allow, so every page showed "the Control Plane answered 403" instead of data. The earlier check of this branch counted HTTP 200 pages, which the error card also returns. Fixed with `--allowed-host control-plane`; the one-command test now signs in with the token and checks that the overview, catalog, ontology and pipelines pages carry data (they failed before the fix, 16 ok after it).

- Founder acceptance in Codespaces (2026-12-26, branch `claude/preview-all`, 2-core machine): `setup` 02:54Z to 03:51Z (57 minutes); every service healthy; the web UI on the private forwarded port; sign-in with the token; the pipelines page with the first run in progress; the ontology graph. Seen on the way: the CLI's step lines print nothing while a step runs, so the image build looks stuck for half an hour (follow-up: stream the build output to the log); the editor's JSON schema flags the digest-pinned feature reference, which the Dev Containers CLI accepts (false positive).

- Fixed after the founder's codespace (2026-12-26): the first run stayed "Running". `setup` ran `morrow-glow up` and queued the run, then postStartCommand ran `start`, a second `up`, which replaced the five containers on the project's own images (dagster-code created 03:51:50, the run's last event 03:52:01; Postgres, RustFS and Polaris kept from 03:49:43), and the run worker died with the old dagster-code. `setup` now builds only the command; `start` does the one `up` and the first run. Open: why the second build produced new image IDs there (all three changed; here a second `up` keeps them), and run monitoring takes up to 30 minutes (`max_runtime_seconds`) to fail a run whose worker is gone.

- The founder's codespace, first complete run (2026-12-26, after the stuck run was marked canceled): `retail_daily` succeeded with no errors in about 4 min 12 s: queued to started 13 s, `bronze_ingestion` (dlt) 3 min 2 s, `mg_retail` (dbt Silver, Gold and tests) 42 s. The same run takes about 1 min 45 s here; ingestion is the part to break down in the next measurement round.

## Known limitations and follow-ups

- The first `up` compiles Open Ontologies from source (about 20 minutes). Publishing prebuilt images waits on D011 and the founder's release approval.
- The six one-shot jobs stay separate services; merging them into one `init` job is a follow-up. The dbt developer containers are replaced by the A3 workspace later.
- `spikes/*` keep the layout of their time.
- The codespace keeps Docker's build cache (about 11 GB of about 18 GB), so that `switch` rebuilds only what a branch changed; founder decision 2026-12-26: keep it for now. Kept for about 25 days, one codespace reaches the 15 GB-months of the free quota; pruning the cache after `setup` (about 7.3 GB kept, about 30 minutes per `switch`) or pulling published images (D011) are the options if that becomes a problem.

## Waiting on the founder

- Review and merge of the stack (A1, A2, A4, then this branch).
