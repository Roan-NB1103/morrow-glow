# ADR-0023: Light and Full profiles; v1.0 is the Light playground

- Status: Accepted (2026-12-29). Decided by the founder in the agent session on 2026-12-29 (option A), after the estimate in `docs/plan/estimate.md`
- Date: 2026-12-29
- Deciders: founder
- Related: `GRAND_DESIGN.md` §0 and §3 (profiles), ADR-0010 (backup), ADR-0011 (sign-in; its v1.0.0 must moves to Full), ADR-0012 (GUI editing), ADR-0019 (one command), ADR-0021 (environments), D007

## Context

The estimate to v1.0 showed that the default local stack stays small (946 MiB idle and 1,864 MiB at the peak of one full run, measured 2026-12-29; about 1 GiB and 2.5–3 GiB estimated at v0.1.0), while the production topology planned for v1.0 (Kubernetes, high availability, external identity provider, cloud profiles, optional Trino, Spark and observability) does not fit a personal computer. The founder wants v1.0 to be a playground: a user clones the public repository and, before touching production platforms such as Microsoft Fabric, AWS, Google Cloud or Snowflake, experiences the concepts of modern data development end to end, without infrastructure or IAM to think about: pipeline development and data modelling with dlt, dbt and Dagster, then the semantic layer and the ontology.

On a 16 GB computer Docker gets 8 GB by default: Docker Desktop limits memory to 50% of the host ([settings](https://docs.docker.com/desktop/settings-and-maintenance/settings/), read 2026-12-29), and WSL 2 assigns 50% of Windows' memory ([.wslconfig](https://learn.microsoft.com/windows/wsl/wsl-config#wslconfig), read 2026-12-29).

## Decision

1. **Two profiles.** *Light* is the Playground profile of `GRAND_DESIGN.md` §3: Docker Compose on one computer, started with `morrow-glow up`. *Full* is the Production profile: Kubernetes and external services. The data contracts, the pipeline definitions, the environments (ADR-0021), the API and the screens are the same in both; they differ only in where things run and how they are operated.
2. **v1.0 is the Light playground, complete.** The learner's path is covered end to end and tested: ingestion with dlt into Iceberg, modelling with dbt (Silver, Gold, tests, SCD2), runs and retries in Dagster, promotion from dev to staging to prod, metrics through the semantic layer, the business ontology, and the read-only MCP. Light needs no cloud account, no Kubernetes and no identity provider.
3. **Light's budget**, measured by the one-command end-to-end test on every release: at most 1.5 GiB idle and 4 GiB at the peak of a full run with one dev editing session open, so that a 16 GB computer with Docker's default 8 GB keeps room for the browser and an editor. A component that would break the budget is not added to Light. Light has no optional services: everything the learner's path needs is in the default stack.
4. **Full is the track after v1.0.** Helm and k3s, cloud profiles (GKE, EKS, AKS, OpenTofu, workload identity, managed PostgreSQL), high availability and its availability target, observability, and optional Trino, Spark, Cube, Marquez and Keycloak belong to Full. They are not v1.0 conditions.
5. **ADR-0011's v1.0.0 must moves to Full.** Team mode (sign-in through an external identity provider, with TLS, role-based authorization and per-person audit) is a must for Full. Light keeps Local mode (ADR-0011): loopback, one person, per-install token. ADR-0012's review and administrator elevation come with Team mode, in Full; editing in Local mode is part of Light (roadmap A3).
6. **Concept map.** v1.0 documents, for each concept of the learner's path, the corresponding feature of Microsoft Fabric, AWS, Google Cloud and Snowflake, each line checked in that vendor's documentation with the date.

## Consequences

- The v1.0 scope shrinks to what runs on one computer; the roadmap's stages v0.2.x to v0.5.x keep their Light items (CDC stage 2, OpenLineage depth, data contracts) and move their Kubernetes, cloud and HA items to Full.
- Light's limits become a release gate; the measurement is added to `deployments/compose/tests/one-command.sh` before v1.0.
- Light must run on arm64 (Apple Silicon) as well as x86_64; every image and wheel is checked on both (the arm64 `psycopg2-binary` wheel is not inspected yet).
- Full's design stays possible: no Light shortcut may change a contract that Full would have to redo (`GRAND_DESIGN.md` §3, portability by contract).

## Alternatives

- **v1.0 with both Light and Full (option B).** Kubernetes and every cloud profile would have to be verified before v1.0, which widens the scope far beyond the 16-week plan (estimated). Not chosen.
- **One profile, sized for a cloud VM.** Fails the founder's aim that a learner can try it on an ordinary computer.
