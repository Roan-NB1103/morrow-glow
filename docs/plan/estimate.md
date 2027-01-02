# Estimate: where the plan lands, to v1.0

Written 2026-12-29 at the founder's request, before E2b part 2. Rough by design past v0.1.0. Every figure says where it comes from: **measured** (command and date), **document** (link, read 2026-12-29), **registry** (PyPI, crates.io, npm, read 2026-12-29) or **estimated** (with its basis). Updated in the PR that changes it ([practices](../practices/development-approach.md), 1.4).

## Profiles (ADR-0023, 2026-12-29; changed by ADR-0027, 2027-01-01)

**Changed on 2027-01-01:** **Full** is v2.0.0, a Kubernetes cluster in the learner's own environment ([ADR-0027](../adr/0027-learning-playground.md)). From section 3 the cluster (k3s) belongs to v2.0.0; cloud profiles, external sign-in, high availability and optional engines come after it. Full's memory is at least about 6.5 GiB at the peak with one server and one agent (estimated: Light's 4 GiB, and k3s' minimum of 2 GB and 512 MB, [requirements](https://docs.k3s.io/installation/requirements)). It must be usable on a 16 GB notebook (founder, 2027-01-01); the budget is set after the spike, and the effort is not estimated until then.

**Light** (v1.0.0): sections 1 and 2, on one computer, within **1.5 GiB idle and 4 GiB at the peak** (16 GB host, Docker's default 8 GB: [Docker Desktop](https://docs.docker.com/desktop/settings-and-maintenance/settings/), [WSL 2](https://learn.microsoft.com/windows/wsl/wsl-config#wslconfig)).

## 1. Today (`main` 6c6eb93)

Measured on 2026-12-29 with `morrow-glow up` in a throwaway project and `docker stats` sampled about every 2 seconds:

| | Value |
|---|---|
| Containers running | 8: postgres, rustfs, polaris, dagster-code, dagster-daemon, dagster-webserver-ops, control-plane, web |
| Idle memory | **946 MiB** (polaris 331, dagster-code 281, daemon 201, webserver-ops 137, postgres 92, rustfs 39, web 7, control-plane 3) |
| Peak during one full run (`retail_daily`) | **1,864 MiB** (dagster-code 940, polaris 449, daemon 211, webserver-ops 157, postgres 116, rustfs 99) |
| Concurrent runs | 1 (`max_concurrent_runs`, `demo/dagster/instance/dagster.yaml`) |
| Images | 177 MB, 959 MB, 1.77 GB (`docker images`) |

## 2. v0.1.0 preview (one machine, Compose)

### Packages added

| Step | Adds | Licenses | Source |
|---|---|---|---|
| E2b part 1 (#144) | dagster-postgres, psycopg2-binary | Apache-2.0; LGPL-3.0-or-later (approved) | registry |
| E2b part 2 | dagster-aws, boto3, botocore, s3transfer, jmespath | Apache-2.0, MIT | registry |
| E2b part 4 | dagster-docker, docker, docker-image-py, regex | Apache-2.0; CNRI-Python (approved) | registry |
| Above, together | 108 → 119 Python packages, 478 → 528 MB installed | | measured |
| Control Plane reads run logs (S3 signing) | hmac 0.13.0, sha2 0.11.3: 12 new crates | MIT OR Apache-2.0 | registry, `cargo tree` |
| Registry | tokio-postgres 0.7.19: 41 new crates | within `deny.toml` | registry, `cargo metadata` |
| Read-only MCP | rmcp 3.17.1 (feature `server`): 48 new crates | within `deny.toml` | registry, `cargo metadata` |
| SQL editor (web) | codemirror 6.0.2 with @codemirror/lang-sql: 17 npm packages | MIT | npm |
| Metrics | metricflow 0.214.0: 22 Python packages next to dbt-oss 2.0.15 (resolves with `uv pip compile`) | Apache-2.0, MIT, BSD, PSF-2.0 | registry, measured |
| Release | syft, grype or trivy, cosign, SLSA generator (CI only, not in images) | Apache-2.0 | license files |

Not chosen, with the reason:

- **gix** (Git in Rust): 120 crates, MPL-2.0 and Zlib are new licenses. Use the `git` program instead.
- **duckdb crate** for the query editor: 56 crates, Zlib is a new license, and it compiles DuckDB into the Control Plane. The query editor (A5) runs DuckDB where the pipeline image already has it; the choice is made in A5's design.
- **dbt-metricflow** (MetricFlow's command line): it requires dbt-core < 1.13, a second dbt. MetricFlow is used as a library, which needs its own DuckDB SQL client. Whether it reads dbt-oss 2's `semantic_manifest.json` is D004's spike; if it fails, the fallback in D004 applies.

### Services, memory and machine

| | Estimate | Basis |
|---|---|---|
| Containers always running | 9: today's 8 and the Docker API filter | ADR-0021 decision 16 |
| Started on demand | one container per staging or prod run (one at a time); one dev editing session per user, browser and pipeline | ADR-0021 decision 16 |
| Idle memory | about 0.9–1.0 GiB | today's 946 MiB; the filter a few MiB (estimated); runs leave dagster-code, so its 281 MiB moves toward the spike's 144 MiB (measured 2026-12-28) |
| Peak | about 2.5–3 GiB | idle, one run container (905 MiB peak, measured 2026-12-28), one dev session (465 MiB after three runs, measured), and a margin for queries and metric compilation (estimated) |
| Images | about 2.9 GB as listed, less on disk where layers are shared | today's sizes and 50 MB of packages (measured) |
| Recommended machine | 4 vCPUs, 8 GiB, 30 GiB disk; Docker given at least 4 GiB | the peak memory above; CPU reached 285% of one core during a run (measured, `docs/preview/stage-2-plan.md`), and a dev session can run next to a prod run |
| Availability | no target: HA is a non-goal of v0.1.0 (`GRAND_DESIGN.md`). On one cloud VM the provider's SLA bounds it: Compute Engine single instance ≥ 99.9% a month ([SLA](https://cloud.google.com/compute/sla)); upgrades stop the stack while `up` restarts it | document |

### Added to v1.0 by ADR-0023 (decisions 7 to 9)

| Item | Adds | Basis |
|---|---|---|
| Learning paths | exercise content, one screen of exercises and progress; checks through dbt tests, Dagster asset checks and the API | no new component expected (estimated); checked when the exercise list is written |
| Prebuilt distribution | published CLI binaries and images, signed, SBOM and provenance, x86_64 and arm64; the release tools of section 2 | images about 2.9 GB as listed (measured); waits on D001, D011 and the founder's approval |
| First-run time | a timing in `deployments/compose/tests/one-command.sh` | target proposed after the first measurement |
| Exercises of level 2 (ADR-0027) | starting and checking each service on its own | not estimated yet |

## 3. After v0.1.0 (rough; written before ADR-0027)

| Stage | Adds | Where it runs | Source |
|---|---|---|---|
| v0.2.x | Helm chart, k3s; dagster-k8s 0.29.35 and kubernetes 37.0.3 (Apache-2.0); external OIDC; optional Keycloak (Apache-2.0, 1,250 MB per pod); CDC stage 2 with a source PostgreSQL (optional) | one k3s node: k3s server 2 cores, 2 GB ([k3s](https://docs.k3s.io/installation/requirements)) on top of the stack, so 4 vCPUs, 8–16 GiB | registry, license files, documents |
| v0.3.x | GKE profile, OpenTofu (MPL-2.0, new license), workload identity, managed PostgreSQL | GKE; nodes in several zones ≥ 99.99% ([SLA](https://cloud.google.com/compute/sla)) | license file, document |
| v0.4.x | EKS, AKS; optional Trino, Spark, Delta (Apache-2.0) | Trino is JVM; production nodes over 32 GB recommended ([Trino](https://trino.io/docs/current/installation/deployment.html)) | documents |
| v0.5.x | optional Cube (Apache-2.0 or MIT), OpenLineage and Marquez (Apache-2.0), policies, data contracts | optional profiles | license files |
| After v2.0.0 | Team mode with external OIDC (a condition for shared installations); optional OpenTelemetry Collector, Prometheus (Apache-2.0), Grafana (**AGPL-3.0**, new license), OpenBao (**MPL-2.0**, new license) | the tested production topology | license files |

The default local stack stops growing at v0.1.0: later stages add optional profiles or deployment targets, not services to the default Compose stack (`GRAND_DESIGN.md`, Tier).

## 4. Open decisions this estimate raises

- **Availability target of a production topology** (after v2.0.0, ADR-0027). Not set anywhere. A target such as 99.9% a month needs more than one replica of the Control Plane and Polaris, PostgreSQL with a standby, and RustFS or a cloud object store with redundancy; it decides the production topology.
- **New licenses** if their components are adopted: MPL-2.0 (OpenTofu, OpenBao), AGPL-3.0 (Grafana; or Prometheus' own UI only).
- **D004**: MetricFlow on dbt-oss 2 (spike).
- **Polaris memory** (the largest idle service, 331 MiB): the lighter-catalog comparison, deferred by the founder on 2026-12-29.
