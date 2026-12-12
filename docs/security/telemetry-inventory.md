# Telemetry and outbound-connection inventory

Which components contact the network on their own, how that is switched off for each pinned version, and the evidence. It implements non-negotiable 9 and the Compose rule "upstream telemetry is disabled by configuration for every component" in `GRAND_DESIGN.md` §3, and threat TM-C4 of the threat model ([PR #6](https://github.com/Roan-NB1103/morrow-glow/pull/6)). When the compatibility matrix exists (upstream compatibility spike, W2–W3), it links here for the telemetry column.

Status: 2026-12-10, roadmap W2; re-reviewed 2026-12-11 (RustFS, PostgreSQL and Polaris re-measured with the hardened observer: same results); Polaris findings F2–F4 updated 2026-12-11 with the W3 Playground service (#16); PyIceberg and the DuckDB write path measured 2026-12-11 with the W3 writer spike (ADR-0006). dlt and PyIceberg measured 2026-12-11 with the Bronze ingestion (W5, `demo/ingestion/`). **Measured** means observed with [`tools/observe-egress.sh`](../../tools/observe-egress.sh) on that date. **Documented** means stated in upstream documentation and not yet measured here. **Unknown** means neither.

## Rules

1. Every component that runs in a profile has a row here before it is pinned. The row names the version examined, the default outbound behavior, the switch and the evidence.
2. The PR that adds or upgrades a pin runs `tools/observe-egress.sh` against the configuration that the profile ships and records the result here. A switch is recorded per pinned version, because upstreams rename switches (dbt did at 1.11).
3. A shipped default profile has no row with status *open*. Release gate G2 holds a release with enabled telemetry (`ROADMAP_16_WEEKS.md`).
4. `morrow-glow doctor` reads the switches of the running stack: today the RustFS update check ([#11](https://github.com/Roan-NB1103/morrow-glow/pull/11)); each newly pinned component's switch is added to `doctor` in the PR that pins it.

## Inventory

### Runtime components

| Component | Tier | Version examined | Default outbound behavior | Switch | Evidence | Status |
|---|---|---|---|---|---|---|
| RustFS | Core | 1.0.7, `rustfs/rustfs@sha256:69bd3c4d…cc68c` | Update check at start-up: DNS query for `version.rustfs.com` | `RUSTFS_CHECK_UPDATE=false` (environment) | Measured: at defaults, `version.rustfs.com.` queried within 90 s. With the switch: nothing in 90 s idle, nothing in 60 s with S3 bucket and object put/get | Done: switch applied in `deployments/compose/compose.yaml`, checked by the smoke test ([#7](https://github.com/Roan-NB1103/morrow-glow/pull/7)) and by `doctor` ([#11](https://github.com/Roan-NB1103/morrow-glow/pull/11)) |
| PostgreSQL | Core | 18.7-alpine, `postgres@sha256:160c9d77…bf58` | None observed | None needed | Measured: nothing in 90 s including `initdb` and start-up | Done ([#7](https://github.com/Roan-NB1103/morrow-glow/pull/7)) |
| Apache Polaris | Core | 1.9.1, `apache/polaris@sha256:f2a9a03f…d61c` (pinned in the W2 spike, #12, and in the Playground, #16) | OpenTelemetry export off: `quarkus.otel.sdk.disabled=true` in `polaris-runtime-defaults-1.9.1.jar` `application.properties`, and upstream docs [^polaris-otel]. **DNS query for `metadata.google.internal` (the GCP metadata server) at defaults**, from the OpenTelemetry GCP resource detector, which the SDK autoconfiguration runs even with the SDK disabled (finding F2) | OTel: leave `quarkus.otel.sdk.disabled` at `true`. Metadata lookup: `OTEL_JAVA_DISABLED_RESOURCE_PROVIDERS=io.opentelemetry.contrib.gcp.resource.GCPResourceProvider` (OpenTelemetry autoconfigure). Not effective: `NO_GCE_CHECK=true`, `GOOGLE_CLOUD_PROJECT`, S3-only storage | Measured 2026-12-11, 90 s: at defaults `metadata.google.internal.` queried; with the switch and the Playground's other settings (S3-only storage, `AWS_EC2_METADATA_DISABLED=true`) nothing. No connection attempts in either run (the measuring host has no external DNS) | Done in #16: switch applied in `deployments/compose/compose.yaml`, checked by the smoke test and by `doctor`; Polaris also runs only on the internal network |
| Apache Iceberg (PyIceberg, iceberg-rust) | Core | PyIceberg 0.12.0 with PyArrow 26.0.1, hashes in `spikes/w3-iceberg-writer/requirements.txt`; proposed reference writer (ADR-0006). iceberg-rust not used | None observed | None needed; the client sets the S3 region and static credentials explicitly, so the AWS SDK in PyArrow has no reason to look for instance metadata | Measured 2026-12-11 with the capture in `spikes/w3-iceberg-writer/run.sh` (packets in the client's network namespace, on a network with a route out, during a full write and read run; a control connection to 192.0.2.1 is seen): DNS lookups only of `polaris` and `rustfs`, no other connection attempt | Done for the writer spike and for the Bronze ingestion (same versions, pinned in `demo/ingestion/requirements.txt`; capture in `demo/ingestion/tests/integration.sh`, same result); re-measure when the bootstrap job (W3) pins it |
| dlt | Core | 1.33.0, hashes in `demo/ingestion/requirements.txt` (Bronze ingestion, W5) | Anonymous usage telemetry on by default [^dlt]. Measured: with no configuration, after a pipeline run the resolved `RuntimeConfiguration.dlthub_telemetry` is true and the anonymous tracker's endpoint is `https://telemetry.scalevector.ai` | `[runtime] dlthub_telemetry = false` in `demo/ingestion/.dlt/config.toml`, and `RUNTIME__DLTHUB_TELEMETRY=false`, which `ingest.py` sets before it imports dlt. Each alone switches the tracker off (measured) | Measured 2026-12-11. (a) Without network (`unshare -n`), a pipeline run to a local filesystem destination: with either switch alone the setting resolves to false and the tracker has no endpoint; with neither, the endpoint above is set. (b) The capture in `demo/ingestion/tests/integration.sh` (packets in the ingest container's network namespace, on a network with a route out, during nine batch loads, a refused tampered batch and a failed wrong-secret load; a control connection to 192.0.2.1 is seen): DNS lookups only of `polaris` and `rustfs`, no other connection attempt | Done in the Bronze ingestion PR: both switches shipped; every load's summary reports the setting and the tracker state, and the end-to-end test checks them. Not in `doctor`: dlt runs as a one-off container, not as a stack service |
| dbt v2 (dbt-oss) | Core | 2.0.15, hashes in `spikes/w6-dbt-version/requirements.txt` (W6 dbt version check, ADR-0013 proposed). dbt Core 1.x: fallback, not pinned | Anonymous usage events on by default, sent to `p.vx.dbt.com` [^dbt]. Also, at defaults dbt v2 downloads its database driver from `public.cdn.getdbt.com` on first use; the spike gives it DuckDB's own library through an ADBC driver manifest instead, so that download never happens | `DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false` (environment). Measured: this switch alone is enough; **`DO_NOT_TRACK=1` alone is not** in 2.0.15, although the documentation says it is (finding F6). The spike sets both | Measured 2026-12-12 with `spikes/w6-dbt-version/run.sh` (packets in the dbt container's network namespace during `debug`, two `build`s and a refused `run`): with the switch, DNS lookups only of `polaris` and `rustfs` and no connection attempt out of the stack network; with both switches unset (positive control) and with `DO_NOT_TRACK=1` alone, `p.vx.dbt.com` is looked up on every run. Without the driver manifest and without a network, `dbt debug` reports that it tried the CDN | Done for the spike; the week-6 Silver/Gold project inherits the client configuration. Re-measure on every dbt-oss upgrade |
| Dagster | Core | Not pinned | Backend and frontend usage telemetry on by default. The webserver UI loads a script from `dagster.io`, so the **user's browser** contacts dagster.io [^dagster] | `telemetry: enabled: false` in `$DAGSTER_HOME/dagster.yaml` | Documented | Planned W7: set in `dagster.yaml`; measure the daemon and webserver, and check in a browser that the UI loads nothing from dagster.io with the switch set |
| DuckDB | Core | 2.0.1 with extensions `iceberg`, `httpfs`, `avro` (checksums in `spikes/w3-iceberg-writer/duckdb-extensions.sha256`) | No usage telemetry found in the documentation [^duckdb]. Known extensions are installed and loaded automatically from `extensions.duckdb.org` when a query needs them | `SET autoinstall_known_extensions = false; SET autoload_known_extensions = false; SET lock_configuration = true;` with extensions pre-fetched and checksummed; `SET enable_external_access = false` where the query path allows it (`AGENTS.md` DuckDB guardrail) [^duckdb] | Write path measured 2026-12-11 (`spikes/w3-iceberg-writer/run.sh`, auto-install and auto-load off, extensions from a read-only directory): DNS lookups only of `polaris` and `rustfs`, no other connection attempt. Query path documented only | Planned W4: measure the sandboxed query path with the settings applied |
| Open Ontologies | Core | Not pinned (not on PyPI or crates.io) | Unknown | — | — | Unknown; measure W8 together with the network-isolation test of ADR-0003 |
| MetricFlow | Core | Not pinned | Unknown; no telemetry documentation found | — | — | Unknown; measure W9 (dbt-metricflow may also inherit dbt's switch) |
| Control plane, MCP gateway, web UI, demo dashboard | Core | Project code, not written yet | Planned: no outbound calls except to configured services; the web UI loads no third-party assets, so the W12 offline rehearsal can pass | — | — | Planned W10–W12: measure each with this tool |
| Optional profiles (OpenTelemetry collector, Prometheus, Grafana, Superset, Cube, Marquez, Keycloak, OpenBao) | Optional | Not chosen | Not examined | — | — | Examine when a profile is added (rule 1) |

### Development and CI tools

These run on developer machines and in CI, not in a profile, so they are outside the offline promise. They are listed because CI and pre-commit runs should not leak repository content either.

| Tool | Version examined | Observed | Note |
|---|---|---|---|
| gitleaks | v8.30.1, `zricethezav/gitleaks@sha256:c00b6bd0…bb7f` | Measured: nothing during `dir` scan of the repository (exit 0) | — |
| actionlint | 1.7.12, `rhysd/actionlint@sha256:b1934ee5…9667` | Measured: nothing during a lint of the repository (exit 0) | — |
| zizmor | 1.33.1 | Not measured | Runs with `--offline` in CI and pre-commit; online audits would call the GitHub API |
| pre-commit, `tools/license_watch.py` ([PR #8](https://github.com/Roan-NB1103/morrow-glow/pull/8)) | — | Not measured | `license_watch.py --online` deliberately queries PyPI, crates.io, npm and Docker Hub; the default offline mode makes no network calls |

## Findings

| ID | Finding | Effect | Action | Status |
|---|---|---|---|---|
| F1 | RustFS 1.0.7 checks for updates at start-up by default. ADR-0002 had left telemetry to W2 and the first Compose draft did not set the switch; this measurement found it | Phones home on every start; breaks the offline promise | `RUSTFS_CHECK_UPDATE=false` in Compose, a smoke-test check, and a README row ([PR #7](https://github.com/Roan-NB1103/morrow-glow/pull/7)) | Fixed in #7 (merged 2026-12-11) |
| F2 | Polaris 1.9.1 at defaults looks up `metadata.google.internal` | On a GCP VM (preview stage 2, ADR-0004) the name resolves; a container that reaches the metadata server can obtain the VM service account's token | Source (2026-12-11, thread dumps with DNS queries held unanswered): `GCPPlatformDetector.isRunningOnGcp` in `com.google.cloud.opentelemetry:detector-resources-support` 0.33.0, called by `io.opentelemetry.contrib.gcp.resource.GCPResourceProvider` (opentelemetry-gcp-resources 1.37.0-alpha) from the SDK autoconfiguration. Switch: `OTEL_JAVA_DISABLED_RESOURCE_PROVIDERS` naming that provider. Polaris also runs on a network without egress, as PostgreSQL in Compose. For stage 2: no or minimal VM service account and block the metadata address from containers (proposal for the stage-2 plan) | Fixed in #16; the stage-2 proposal stays open |
| F3 | Polaris 1.9.1 at defaults bootstraps realm `POLARIS` with a generated root principal and **prints its client secret to standard output**, so it lands in `docker logs` | A secret in logs, against the rule "never plaintext in repo, config exports or logs" (`GRAND_DESIGN.md` §2; threat TM-C7, #6) | The Playground bootstraps the realm with the admin tool from a generated secret before the server starts; the smoke test checks every container log for every secret value and for the phrase Polaris prints. Not telemetry; recorded here because the measurement found it | Fixed in #16 |
| F4 | Polaris 1.9.1 defaults to `polaris.persistence.type=in-memory` | Catalog state is lost on restart | `relational-jdbc` in PostgreSQL (database `polaris`, own role); smoke test: a catalog survives a restart; `doctor` fails on in-memory | Fixed in #16 |
| F5 | Dagster's UI loads telemetry JavaScript from dagster.io in the user's browser | Outbound from the browser, which a container capture does not see | W7: browser check with the switch set | Open |
| F6 | dbt-oss 2.0.15 still tries to send usage events with `DO_NOT_TRACK=1` alone (it looks up `p.vx.dbt.com` on every run); the documentation lists it as an alternative to `DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false` | A deployment that relies on `DO_NOT_TRACK` and has a route out phones home on every dbt run | Set `DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false` (and keep `DO_NOT_TRACK=1`); `spikes/w6-dbt-version/run.sh` checks both switches separately on every upgrade. Reporting it upstream is public communication and waits for the founder | Worked around in the W6 spike; upstream report not filed |

## How to measure

```sh
sudo tools/observe-egress.sh [-t SECONDS] [-x COMMAND] -- [DOCKER_RUN_OPTIONS...] IMAGE [ARGS...]
sudo tools/observe-egress-controls.sh   # self-test of the observer (10 checks), about 30 s
```

The observer starts a holder container on a fresh bridge network, runs `tcpdump` inside the holder's network namespace, then starts the target in that namespace. It prints the DNS names queried and the outbound TCP and UDP attempts, and exits 0 when there were none, 1 when there were, 2 when the observation failed. `-x` runs a host command after start-up to exercise the service; `$EGRESS_CONTAINER` names the target. The target's logs are not printed, because some images write secrets to them (F3). The target starts only once `tcpdump` reports that it is capturing. Exit 2 also covers an incomplete observation: setup failed, or the target exited with a non-zero code and nothing was seen (its code paths may not have run). DNS questions of any type are reported (A, AAAA, MX, SVCB, ...).

Examples used for the rows above (throwaway credentials, observation only):

```sh
sudo tools/observe-egress.sh -t 90 -- -e RUSTFS_ACCESS_KEY=... -e RUSTFS_SECRET_KEY=... \
  -e RUSTFS_CONSOLE_ENABLE=false -e RUSTFS_CHECK_UPDATE=false rustfs/rustfs:1.0.7@sha256:...
sudo tools/observe-egress.sh -t 90 -- -e POSTGRES_PASSWORD=... postgres:18.7-alpine@sha256:...
sudo tools/observe-egress.sh -t 90 -- apache/polaris@sha256:...
```

Limitations:

- **No external DNS where these were measured.** A phone-home shows up as a DNS query and the connection that would follow is not seen. Any query for an external name counts as a finding.
- **Only the observation window.** A check that runs later or on a timer (daily update checks) is missed if the window ends first. Rows state the window.
- **Only exercised code paths.** Idle start-up plus the listed actions; other features may call out.
- **IPv4 only.** Traffic from the browser, the host or other containers is not captured (see F5).
- Needs Linux, root, `tcpdump`, `nsenter` and Docker. It is a measurement tool, not a runtime control: the runtime control is the network layout (internal networks without egress, `GRAND_DESIGN.md` §3) plus the switches above.

## Sources

[^polaris-otel]: Apache Polaris documentation, "Telemetry", main branch: <https://github.com/apache/polaris/blob/main/site/content/in-dev/unreleased/telemetry.md>; and `application.properties` inside `org.apache.polaris.polaris-runtime-defaults-1.9.1.jar` in the image above. Read 2026-12-10.
[^dlt]: dlt documentation, "Telemetry": <https://dlthub.com/docs/reference/telemetry>. Read 2026-12-10.
[^dbt]: dbt documentation, "Anonymous usage stats": <https://docs.getdbt.com/reference/global-configs/usage-stats> (source <https://github.com/dbt-labs/docs.getdbt.com/blob/current/website/docs/reference/global-configs/usage-stats.md>); events in <https://github.com/dbt-labs/dbt/blob/1.latest/core/dbt/tracking.py>. Read 2026-12-10. dbt v2: the same page in its v2 version (switches `DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS` and `DO_NOT_TRACK`, events in `crates/vortex-events/src/event_functions.rs`) and "dbt v2 networking requirements" <https://docs.getdbt.com/docs/local/dbt-networking-requirements>, read 2026-12-12.
[^dagster]: Dagster documentation, "Telemetry": <https://dagster.io/docs/about/telemetry>. Read 2026-12-10.
[^duckdb]: DuckDB 2.0 documentation, "Securing DuckDB" and "Securing extensions": <https://duckdb.org/docs/2.0/operations_manual/securing_duckdb/overview>, <https://duckdb.org/docs/2.0/operations_manual/securing_duckdb/securing_extensions>. Read 2026-12-10.
