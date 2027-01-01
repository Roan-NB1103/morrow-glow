# ADR-0027: A learning playground; Light is v1.0.0, Full is v2.0.0

- Status: Proposed (2027-01-01). Decisions 1 to 5 record what the founder said in the agent session on 2027-01-01. Decisions 6 to 9 are the agent's proposal and are accepted with the merge. Decision 9 changes the founder's own decision 5 of ADR-0023 (Team mode was a must for Full).
- Date: 2027-01-01
- Deciders: founder
- Related: changes ADR-0023 (decisions 1, 4 and 5: Full was the production profile, without a version); ADR-0010 (backup), ADR-0011 (sign-in), ADR-0019 (one command), ADR-0021 (environments); [estimate](../plan/estimate.md)

## Context

The project began as one data platform that bundles the open-source modern data stack. ADR-0023 (2026-12-29) turned v1.0 into a learning playground, but kept Full, with Kubernetes, as a production platform for later. The founder has now sharpened the concept: the whole project is a playground for engineers who learn the modern data stack, and learning includes **building and running** the platform, not only using it.

Someone who meets these technologies for the first time usually has the company's cloud platform to try them on. There, an experiment can disturb the shared dev, staging and prod environments; it also costs money and needs permissions (the agent's addition).

## Decision

### The concept (founder)

1. **For whom and what for.** morrow-glow is a learning playground for engineers who learn the modern data stack, mainly on their own. It is a sandbox that belongs to one learner, where they try the technologies for the first time without touching a company's dev, staging or prod environment.
2. **Building is part of learning.** Learners go through how each service is set up and connected, as far as their level allows, and may use an AI assistant for help.
3. **Full** is the playground with Kubernetes: the learner creates and manages a cluster in their own environment, and practises and tests on it.
4. **Light** is the same playground without Kubernetes and what needs it. A learner can extend Light to Full later and keep their environment.
5. **v1.0.0 is Light, complete. v2.0.0 is Full, and Full must be usable on a notebook with 16 GB of memory.**

### How (proposed)

6. **Three levels**, so that a learner starts where they stand. Each has exercises that are checked automatically (ADR-0023, decision 7).

   | Level | The learner | Profile |
   |---|---|---|
   | 1. Use | writes SQL, models data, runs pipelines, defines metrics on a stack that is already connected | Light |
   | 2. Build | sets up and connects the services one by one, changes their settings, breaks and repairs them, promotes from dev to staging to prod | Light |
   | 3. Operate | creates a cluster, deploys the services on it, upgrades and scales them, recovers from failures | Full |

7. **Extending keeps the learner's work.** The tables, saved models, pipelines, metrics and charts made in Light are there in Full, and Light stays usable until the learner removes it. An automated test proves it before v2.0.0. First candidate: the backup and restore of ADR-0010, because it already carries all of these between two Compose installations. Restoring into a cluster is new work, and a backup holds secrets, so a spike decides.
8. **The AI assistant is the learner's own.** morrow-glow ships no model and no API key, and works without an assistant. It gives an assistant what it needs to help: the exercise text, the documentation and read-only access through the MCP server. An assistant may send what it reads to its vendor, so by default the MCP server offers the synthetic data only; data that a learner added themselves (v0.2.0) needs their explicit consent. Levels 2 and 3 also need the state and the logs of services, without secrets; that is designed with the exercises.
9. **Cloud, high availability and team use come after Full**, without a date: managed Kubernetes (GKE, EKS, AKS), an availability target, external sign-in (Team mode, ADR-0011) and the optional engines. Team mode stays a condition for any installation that several people use or that is reachable from outside the learner's computer. Until then both profiles listen on the loopback address only.

Unchanged from ADR-0023: Light's memory budget (1.5 GiB idle, 4 GiB at the peak), the concept map to Microsoft Fabric, AWS, Google Cloud and Snowflake, the learning paths, the prebuilt distribution, and the same contracts, definitions, API and screens in both profiles.

## Consequences

- **v1.0.0 keeps the scope of ADR-0023** and gains the exercises of level 2. **v2.0.0** adds a local cluster, deployment definitions for every service, the extension from Light and the exercises of level 3. Its effort is not estimated yet; the spike below comes first.
- What Light stores must stay movable to Full: a change in v1.0.0 that would break decision 7 is not made.
- **Full needs more memory than Light.** k3s asks for at least 2 cores and 2 GB for a server and 1 core and 512 MB for each further node ([requirements](https://docs.k3s.io/installation/requirements), read 2027-01-01). With Light's peak of 4 GiB that is at least about 6.5 GiB for one server and one agent, before the copies of a service that an exercise may add (estimated). Docker's default of 8 GB on a 16 GB computer leaves little room, so fitting a 16 GB notebook (decision 5) is work of its own in v2.0.0. Candidates, to be measured: one node by default and a second only for the exercises that need it; exercises that start only the services they use; memory limits for each service; a lighter catalog than Polaris (the largest idle service, 331 MiB).
- **Light and Full do not run at the same time** on a computer of 16 GB (estimated).
- The stack that `up` starts hides how it is built. Level 2 needs each service to be startable and testable on its own.
- Nothing is relaxed in security: loopback only, no default credentials. A cluster does not give this by itself: k3s opens ports for its API (6443), its network (8472/UDP) and its metrics (10250) to the other nodes. A way of running it that cannot keep them off the learner's network is not adopted.

## Alternatives

- **Light and Full both in v1.0.0.** The founder's first wording on 2027-01-01, withdrawn the same day: a learner gets a complete Light earlier, and Full builds on it.
- **Keep ADR-0023: Full as a production platform.** The project would stop teaching where Kubernetes, which the learner will meet at work, begins. Not chosen by the founder.
- **Practise Kubernetes on a cloud account.** Needs money and permissions, which is what the playground avoids.
- **A hosted sandbox.** Nothing to install, but it costs the project money and holds other people's accounts.

## Before Full is built

A spike chooses how the cluster runs on a learner's computer (k3s directly, k3d or kind; Apache-2.0, MIT and Apache-2.0) and measures memory, start time and the extension from Light, on x86_64 and arm64. It passes only if the learner's path in Full runs on a computer with 16 GB, next to a browser and an editor, and if everything published on the host listens on `127.0.0.1`. A component with a new license still needs the founder's approval.
