# ADR-0028: `up` asks what to install, and the ontology follows in the background

- Status: Proposed (2027-01-01). Decisions 1 to 4 record what the founder asked for in the agent session on 2027-01-01; 5 to 7 are the agent's proposal and are accepted with the merge.
- Date: 2027-01-01
- Deciders: founder
- Related: ADR-0019 (one command), ADR-0003 (Open Ontologies), ADR-0025 (metrics), ADR-0023 (Light and Full; its decision 8 is the prebuilt distribution)

## Context

The first `up` took more than 20 minutes, most of it compiling Open Ontologies, and showed little while it worked. Nobody wants to start a tool that way.

## Decision

1. **A choice before the work.** `up` asks for the edition (Light; Full is shown and planned for v2.0.0), then **Full install** (suggested) or **Select features**. It shows the disk space and time and asks for a confirmation.
2. **One progress bar**, always in the same place. The full output goes to `data/local/up.log`. The CLI speaks English only.
3. **The ontology is installed in the background.** `up` ends when everything else runs. The web UI shows the progress in the corner of every page and uses the ontology when it is ready, without a restart.
4. **A later `up` keeps the choice** and builds only what changed. It asks for a confirmation only when something large is missing. `--select` asks again, `--rebuild` builds the images from the beginning.
5. **The optional features are Metrics and Ontology.** MCP joins them in v0.2.0, Kubernetes with Full. Leaving Metrics out only turns its page off: MetricFlow is about 10 MB of the pipeline image, so removing it would save neither time nor space worth a second image.
6. **The engine is a file, not part of the image**: `data/local/ontology/open-ontologies`, mounted read-only into the Control Plane. It is built from the same pinned commit as before, in Docker, and runs in the same container with the same rights.
7. **Without a terminal `up` asks nothing** and installs everything, so scripts and codespaces keep working. `--with all`, `--with none` or `--with metrics,ontology` chooses.

## Consequences

- Measured on 2027-01-01 with 4 processors, without the download of the service images: about 6 minutes to the web UI (the images 4 minutes with an empty cache, the services 1 to 2), then 11 minutes for the ontology in the background. A later `up` took 8 seconds while the stack was running.
- `GET /api/v1/features` tells the web UI what is installed.
- The engine is no longer part of the image and its digest. Who can change the file can use Docker on the same computer anyway.
- The installation belongs to no terminal. `down` stops it; the next `up` goes on from the crates that are already compiled.
- The progress of the engine's build is partly an estimate: cargo counts crates, and one C++ library takes half of the time.
- The Ontology page returns to the menu, marked *preview*, where the ontology is installed.

## Alternatives

- **Publish prebuilt images** (ADR-0023, decision 8). The real answer to the waiting, for every feature. It needs the founder's approval to publish, a registry, signatures and the notices of everything in the images. This decision stays useful then: the same questions, with a download in place of a build.
- **Leave the ontology out by default.** Shorter, but the feature would stay unknown.
- **A second container for the engine.** Would give it a network port that it does not have today.
