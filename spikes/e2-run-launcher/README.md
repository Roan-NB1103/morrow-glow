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
spikes/e2-run-launcher/e2e.sh current-fast   # 3 runs, today's launcher, queue checked every 1 s
spikes/e2-run-launcher/session-start.sh      # a warm editing session, from create to usable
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

## A warm editing session (candidate, not decided)

Second candidate, compared at the founder's request on 2026-12-28: in dev, a
code location container for one editor is started when the pipeline editor
is opened and stopped when nobody uses it (as dbt's Studio IDE starts a
development session when it opens and stops it one hour after the last
compile, preview or run, docs.getdbt.com, checked 2026-12-28). Runs from that
editor run inside it, like Dagster+'s non-isolated runs ("a standing, shared
container for each code location", tag `dagster/isolation: disabled`,
dagster.io run-isolation page); staging and prod runs, started by schedules
and promotions, keep a container per run (as Databricks recommends its
slower standard mode for scheduled jobs). OSS Dagster 1.13.33 has no such
tag (no `dagster/isolation` in its source): it needs a run launcher of our
own that sends a run to the session's code location or to a new container.

Measured 2026-12-28:

- Session start to usable (`session-start.sh`, create to first healthy gRPC
  check, median of 5): 21.2 s (19.3 to 22.1 s; 32.3 s on the first round,
  cold disk cache). Most of it is entry.sh's dbt parse (7.2 s) and two
  definition loads; with the manifest built into the image it would be about
  14 s, estimated.
- A run in a warm session (`e2e.sh current-fast`): queued to run start 7.5,
  7.0 and 6.5 s, against 7.4 to 10.5 s with Dagster's default 5 s queue check
  and 14.2 to 15.3 s with a container per run. What remains is the run
  process's own start (imports and definitions, about 4 s, `startup.sh`) and
  the queue check.
- Memory while warm: 144 MiB before the first run, 465 MiB after three runs
  (the session's code location keeps what the runs loaded); nothing when no
  session is open.

Design points for the session, from the founder's review of 2026-12-28:

- One session per user, browser (user agent) and pipeline: every tab of that
  key reaches the same container, the same draft and the same run; a second
  tab never starts a second container, keeps a second draft or starts a
  second run (an edit carries the draft version it was made on and a stale
  one is refused; a run request for the draft version already running
  returns that run).
- Liveness by a lease, not by page events: one tab per browser holds a Web
  Lock for the key and renews the lease; the others follow it through a
  BroadcastChannel and take the lock over when that tab closes. Chrome checks
  the timers of a page hidden for 5 minutes only once a minute
  (developer.chrome.com, "Heavy throttling of chained JS timers", Chrome 88),
  so the lease must outlast a minute without renewal; a close sends a release
  (sendBeacon on pagehide) as a hint only, and an idle limit stops a session
  kept open with nobody editing or running.
- Starting is idempotent and authorized: concurrent starts for one key make
  one container; a user has a bounded number of sessions.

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
