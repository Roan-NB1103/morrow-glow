# Spike: a container per pipeline run (ADR-0021, E2)

Question: if every Dagster run starts in a new container of the pipeline image
(Dagster's `DockerRunLauncher`) instead of a new process in the long-running
code location's container, how much later does the first step start, and
what does it cost in memory? It is one candidate for E2 (it keeps each
environment's secrets in its own run containers, ADR-0021 decision 2, and
nothing per environment stays running). These are measurements only: no
run-start design is decided yet.

Pass criteria, set before the measurement: at most 30 s added per run, the
same idle memory, and a Docker API filter that refuses everything but what
the launcher needs.

## How to run (for developers)

```sh
spikes/e2-run-launcher/startup.sh            # start-up parts, 5 new containers each
spikes/e2-run-launcher/startup.sh --double   # the same with every SQL model copied once
spikes/e2-run-launcher/e2e.sh current        # 3 runs of retail_daily, today's launcher
spikes/e2-run-launcher/e2e.sh docker         # 3 runs, a container per run
```

`e2e.sh docker` needs the two spike images, built from the pipeline images
and the wheels in `launcher-requirements.txt` (downloaded with
`pip download --no-deps`, checked against the hashes on install):

```sh
docker build --build-context wheels=DIR --target daemon -t mg-spike-daemon:local -f spikes/e2-run-launcher/Dockerfile .
docker build --build-context wheels=DIR --target worker -t mg-spike-worker:local -f spikes/e2-run-launcher/Dockerfile .
```

`e2e.sh docker` gives the daemon the Docker socket itself and copies the code
location's secret files for the run containers: a measurement set-up for a
throwaway machine, not a design.

## Results (measured 2026-12-28)

Machine: the agent's cloud container, 4 CPUs, 16 GB, images local (no pull).
Pipeline: `retail_daily`, 23 assets and 201 checks, the small CDC fixture.

Start-up parts (`startup.sh`, median of 5 new containers):

| Part | Models as today | Models doubled (38 assets) |
|---|---|---|
| Container create, start, remove | 0.2 s | 0.2 s |
| Container + `import dagster, dagster_dbt` | 3.1 s | 3.1 s |
| dbt parse (`dg utils refresh-defs-state`) | 7.2 s | 7.5 s |
| Definitions built from the manifest (imports included) | 3.8 s | 4.2 s |

End to end (`e2e.sh`, Dagster's own event times; run 1 loads every batch,
runs 2 and 3 find nothing new):

| | Queued → run start | Run start → first step | Whole run (queued → end) |
|---|---|---|---|
| Today, run 1 / 2 / 3 | 7.4 / 10.5 / 7.8 s | 7.1 / 5.6 / 5.8 s | 69.6 / 42.5 / 39.7 s |
| Container per run, run 1 / 2 / 3 | 14.2 / 14.9 / 15.3 s | 5.5 / 5.7 / 6.3 s | 81.3 / 48.9 / 50.0 s |

An earlier pair of runs gave 80.4 s today and 80.9 s with a container per run
for run 1, so a run 1 difference is within noise; runs 2 and 3 are steadily
about 8 s slower.

Memory: idle before any run 747 MiB today and 745 MiB with a container per
run (the code location 144 and 146 MiB, the daemon 113 and 112 MiB). While a
run goes, all containers together peak at about 1.3 to 1.4 GiB in both modes;
the run container itself peaks at 905 MiB on the full load and about 400 MiB
on the runs with nothing new, and is gone when the run ends.

## What the numbers say

- **About 6 to 10 s added per run** (pass: at most 30 s). Today's launcher
  already starts a new process per run that imports Dagster and builds the
  definitions; the container adds the start of the container and
  `scripts/entry.sh`, whose dbt parse (about 7 s) is most of the difference.
- **Remove the parse from the run start:** generate the manifest once, when
  the image is built and, once definitions are edited in the UI (A3), when a
  change is applied; the run container reads it. That leaves the container
  start (0.2 s) plus noise, estimated.
- **Growth with the project:** doubling the models adds 0.4 s to building
  the definitions and 0.3 s to the parse; checks were not doubled.
- **Idle memory is unchanged**, and per environment nothing stays running.

## Not passed yet: the Docker API filter

A path and method allowlist in front of the socket (the usual "socket proxy")
is not enough: `POST /containers/create` carries the whole container in its
body (bind mounts of `/`, `Privileged`, host network, added capabilities), so
a caller allowed to create containers is root on the host. A filter has to
read that body. Options, for the founder (an authentication boundary,
AGENTS.md section 4):

1. A small filter of our own between the daemon and the socket: it lets
   through only create, start, inspect, wait, stop and remove; a create only
   with the pipeline image, the environment's own volumes and secret files,
   the hardened settings above and the run label; never a pull (images stay
   local, D011). About 300 lines with its tests, estimated; the project owns
   a security boundary.
2. Rootless Docker or Podman for the run containers: no host root behind the
   socket, but every user machine needs that set-up.
3. Kubernetes (`K8sRunLauncher` with a namespace and RBAC per environment):
   the native form for scale-out (ADR-0020), not for the local Compose demo.

## Other findings

- `dagster-docker` 0.29.33 and `docker` 7.2.0 are Apache-2.0; they need
  `docker-image-py` 0.2.0 (Apache-2.0) and `regex` 2026.12.31, whose license
  is `Apache-2.0 AND CNRI-Python` (PyPI metadata, checked 2026-12-28). CNRI-Python is not in
  `docs/dependencies/inventory.toml` yet: a new license, for the founder.
- The launcher pulls an image it cannot find (`client.images.pull` on
  `ImageNotFound`); the filter has to refuse pulls.
- Run containers need each secret as a file on the host to mount; today's
  Compose secrets come from environment variables. E2 has to write the
  environment's secret files (mode 0400, its user) for the launcher.
