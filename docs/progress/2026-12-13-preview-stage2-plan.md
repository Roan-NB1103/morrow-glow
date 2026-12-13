# W7: preview stage 2 plan, cost estimate and Codespaces review environment

- Date: 2026-12-13
- PR: [#49](https://github.com/Roan-NB1103/morrow-glow/pull/49) (draft), branch `claude/m2-preview-stage2-plan`, from `main` (independent; it refers to the Dagster stack of #48 but changes no code)
- Milestone: M2 (approved), roadmap W7, deliverable "preview stage 2 plan and cost estimate (ADR-0004; [H] spending approval and VM creation)"
- Decision record: [ADR-0004](../adr/0004-preview-environment.md) (accepted; stage 2 "sized from the resource measurements", "cost estimate approved before creation"), amended by this PR: stage 2 on GitHub Codespaces within the free quota (founder decision 2026-12-13, "Revision 2" below).

## Acceptance test

1. The VM size comes from a measurement of the current stack, not an assumption: peak memory and CPU per container and in total, disk for images, packages and data.
2. Every price has a source, an ID and a retrieval date, in JPY and USD; the monthly total is computed for several running patterns.
3. The design keeps ADR-0004's rules: no public port, access only through the tunnel after Google sign-in, no credential with the agent.
4. The setup is written as commands whose flags exist in the current `gcloud`, and nothing is created.
5. Acceptance checks and teardown for stage 2 are stated.

## Result

All five hold: [`docs/preview/stage-2-plan.md`](../preview/stage-2-plan.md).

- Measured: all containers together peak at 1,285 MiB and 285% CPU on the demo dataset (28 days, 4,529 orders); disk 4.3 GB (images 3.2 GB, packages 1.0 GB, data 65 MB).
- Proposed: `e2-standard-2` (2 vCPUs, 8 GiB) with 30 GiB balanced disk in Tokyo, no external IP, Cloud NAT for outbound, nightly stop.
- Cost: about **7,535 JPY (47 USD) a month** running 16 h a day, 10,958 JPY always on, 2,608 JPY at 4 h a day, 621 JPY stopped. The free trial (300 USD for 90 days, new customers only) covers the first 90 days always on.

### Revision, 2026-12-13 (founder request)

The founder asked to keep the review environment free or as cheap as possible while the project's end point and duration are open. The plan now starts with "Free and minimal options first": seven options from no cost (static previews; the founder's PC; GitHub Codespaces within the free quota) to the scheduled VM, each with its cost, sign-in, limits and what was checked. Proposal: static previews plus Codespaces now (both free, and a GitHub account without a payment method cannot be billed for Codespaces), the VM later. Found while revising: the tunnel's public hostname needs a domain on Cloudflare (about 1,780 JPY a year for a `.com`), which the first version had left out.

### Revision 2, 2026-12-13: Codespaces (founder decision)

The founder chose GitHub Codespaces within the free quota ("はい、Codespacesの無料枠で進めてください"), asked for the decisions and considerations before implementation, approved them, and added: expect use from v0.1.0 until v1.0.0, stop the environment automatically so that no time is wasted, and watch it from the agent's scheduled runs.

Acceptance test (stated before implementation):

1. A dev container with pinned image and Feature and hash-pinned tools brings up the whole stack and launches one run of every asset without manual steps; only the read-only Dagster UI is forwarded, as a private port.
2. One codespace can be moved between branches of this repository (`switch`), refusing branches that change `.devcontainer/`, and restarts without a second first run.
3. The codespace's `GITHUB_TOKEN` does not reach the stack's containers.
4. Automatic stops: GitHub's idle timeout is not defeated by the scripts (no terminal output from the stack), and a watchdog workflow stops codespaces that run too long, never deletes, and is tested.
5. ADR-0004 amended; a founder guide with setup, cost guards, security rules and what is not verified; inventories updated.

Result: 1 to 5 hold, except what needs Codespaces itself (below).

- `.devcontainer/devcontainer.json`, `.devcontainer/preview.sh` (`setup`, `start`, `switch`, `status`), `.devcontainer/install-tools.sh` with `.devcontainer/requirements-tools.txt` (uv 0.11.32, hashes for x86_64 and aarch64).
- `.github/workflows-pending/codespaces-watchdog.yml` with `.devcontainer/tests/test_watchdog.py` (six tests, also a pre-commit hook).
- [ADR-0004](../adr/0004-preview-environment.md) "Amendment 2026-12-13"; guide [`docs/preview/codespaces.md`](../preview/codespaces.md); [`stage-2-plan.md`](../preview/stage-2-plan.md) marked as decided (the VM stays the option for when the quota no longer suffices); inventory entries for the image, the Feature and uv; a telemetry inventory row; `/.devcontainer/` in `CODEOWNERS`.

Evidence (2026-12-13, outside Codespaces: the agent cannot create codespaces, and its GitHub access gets 403 on the Codespaces API):

- The pinned image `mcr.microsoft.com/devcontainers/python@sha256:b4fbd7b4…556d` run as uid 1000 with `--network host`, the host's Docker Engine 29.9.3 and Compose through the mounted socket and CLI (in place of the docker-in-docker Feature), the repository and a local bare copy of its remote at the same paths, `COMPOSE_PROJECT_NAME=mg-dctest`, and `GITHUB_TOKEN` set to a canary value.
- `setup`: six steps ok (9–19 s with warm caches). `start`: six steps ok in 1 min 47 s; the first run (`0585d0cf…`) ended `SUCCESS`; `/server_info` answered (Dagster 1.13.33); `status` listed the nine services and HTTP 200.
- Restart: the stack's containers stopped with `docker stop`, then `start`: ok in 41 s, no new first run.
- `switch claude/m2-run-failure-retry` (a branch without `.devcontainer/`): exit 3 after the fetch, checkout and stack unchanged. `switch bad..name`: exit 2.
- `switch test-switch` (this branch plus one commit outside `.devcontainer/`): all 15 steps ok in 1 min 49 s; the three volumes were created anew, the run history held only the new run (`3124a2ff…`), which ended `SUCCESS`; the checkout was clean on `test-switch`.
- Canary: absent from the environment of all nine stack containers (`docker inspect`), present only in the dev container.
- Repeated after merging `main` (#50, #51, #52; #51 adds the Dagster daemon): `setup` ok; `start` ok in 1 min 41 s, first run `71738582…` `SUCCESS`; canary absent from all ten stack containers; `switch test-switch` ok in 1 min 47 s with three new volumes, run `975ce86e…` `SUCCESS`; `switch claude/m2-run-failure-retry` refused.
- Disk: dev container image 2.44 GB; stack images 3.15 GB (Polaris 1.17, Polaris admin tool 0.85, RustFS 0.50, PostgreSQL 0.45, Python slim 0.18); `data/local` 1.3 GB (Dagster packages 481 MB, dbt runtime 390 MB, ingestion packages 354 MB, uv 65 MB, landing data 5.7 MB); package caches 1.0 GB; volumes 60 MB. About 8 GB per codespace.
- `shellcheck` clean; `actionlint`, `zizmor` and `gitleaks` pass on the watchdog; `python3 tools/license_watch.py`: 39 entries, 0 failures, 0 warnings.
- Codespaces facts from docs.github.com, read 2026-12-13: billing and quota, idle timeout and the 12-hour maximum lifetime ("Stopping and starting a codespace", "Setting your timeout period"), retention ("Configuring automatic deletion"), private ports, the `GITHUB_TOKEN` in a codespace, the REST endpoints and their fine-grained permissions (OpenAPI description); Actions minutes are free for public repositories on standard runners.

Found while verifying:

- **Landing files are mode 0600.** The generator writes through `mkstemp`; the ingestion container (uid 10010, read-only mount) cannot read them when an unprivileged user generated them. `preview.sh` makes them world-readable after generation, as `demo/ingestion/tests/integration.sh` does. The generator itself is unchanged.
- **`reset.sh --yes` fails once Dagster has run** (bug on `main` since the Dagster PR #48): it reads `compose.yaml` only, so the `dagster-data` volume of `demo/dagster/compose.dagster.yaml` stays and the script exits 1 with "not removed". The command in `demo/dagster/README.md` that also removes it needs the `MG_DAGSTER_*`/`MG_DBT_*` variables to be set. `preview.sh switch` takes the Dagster stack down with those variables first. Proposed as a separate fix.
- **The install scripts' pip fallback cannot install the Dagster set** (bug on `main`): `--platform manylinux_2_28_<arch>` accepts only that tag, and cffi 2.1.1 ships manylinux_2_17 wheels only. The codespace installs hash-pinned uv first, so the scripts use uv. Proposed as a separate fix.
- The docker-in-docker Feature cannot be built from the agent's environment (its package hosts are not reachable), and Moby is not published for Debian 13, hence the bookworm image.

Not verified: anything of Codespaces itself (first creation and its duration, the Feature's Docker daemon, the private port and its sign-in, a phone browser, the idle timeout with the stack running) and the watchdog against the real API. The founder's first codespace is the acceptance check.

## Evidence

- Measurement: `demo/dagster/tests/integration.sh` of #48 at 2c0db7e, with `demo/generator/generator.toml` in place of `tests/small.toml` in an untracked copy, and `docker stats --no-stream` in a loop until the test ended: 85 samples over 192 s; the test printed 64 `ok` lines and no `not ok`. Volume sizes from `docker system df -v` every 20 samples.
- Prices: Google's SKU catalogue (cloud.google.com/skus) through Firecrawl's `cloudbilling-googleapis-com` catalogue provider, `cloud-pricing/search` with region `asia-northeast1` and `cloud-pricing/records_get` with currency JPY, 2026-12-13 02:24–02:28 UTC, publication 2026-12-13. Cross-check: the Iowa prices of `e2-standard-2` (0.06701142 USD), `e2-highmem-2` (0.09039966) and `e2-medium` (0.03350571) on cloud.google.com/products/compute/pricing/general-purpose equal cores times the core price plus GiB times the RAM price.
- Free trial: docs.cloud.google.com/free/docs/free-cloud-features (last updated 2026-12-10). IAP source range: docs.cloud.google.com/iap/docs/using-tcp-forwarding (last updated 2026-12-10). Instance schedules (service agent permissions, 15-minute tolerance, one schedule per VM): docs.cloud.google.com/compute/docs/instances/schedule-instance-start-stop (last updated 2026-12-10).
- Revision sources (read 2026-12-13): docs.github.com "GitHub Codespaces billing" (free quota 120 core-hours and 15 GB-months; 2-core 0.18 USD an hour; usage blocked at the quota without a payment method; default dev container image not counted as storage), "What are GitHub Codespaces?" (2 cores, 8 GB memory, 32 GB storage at the smallest), "Forwarding ports in your codespace" (private by default, visible only to the owner), "Getting the most out of your included usage" (30-minute idle timeout); Cloudflare One docs "Create a tunnel (dashboard)" (a published application selects a domain of the account) and "Published applications" (routed by a DNS record); pricing.registrar.cloudflare.com (`.com` 11.17 USD to register and renew); docs.docker.com "Docker Desktop license agreement"; aws.amazon.com/free (up to 200 USD over 6 months). Nothing was created or signed up for.
- `gcloud` 570.0.0: every flag in the plan's commands appears in the local `--help` of its command (`compute instances create`, `networks create`, `networks subnets create`, `routers create`, `routers nats create`, `resource-policies create instance-schedule`, `firewall-rules create`, `compute ssh`, `billing budgets create`). No command was run against Google Cloud.

## Not in this PR

- Creating anything: project, billing, budget, network, VM, tunnel or Access application ([H]).
- Installing the stack on a VM, and the stage 2 acceptance checks (after creation).
- Re-measurement for the M3–M4 components (control plane, Open Ontologies, MetricFlow, UI).
- Creating a codespace, the token or the environment of the watchdog, and moving the workflow ([H]).
- The fixes on `main` for `reset.sh` and for the install scripts' pip fallback (separate PRs).
- The dev container on the other open branches (#50 to #53): they get it when they merge `main` after this PR; until then `switch` refuses them (exit 3), and a codespace created on such a branch has no configuration.

## Waiting on the founder

1. **Review this PR,** including `.devcontainer/` (code that runs in your codespace) and the ADR-0004 amendment; the move of D014's wording in `AGENTS.md` from Google sign-in to GitHub sign-in for stage 2 is yours to write.
2. **Once, before the first codespace ([H]):** billing check (no payment method, or a 0 USD Codespaces budget) and usage emails; Codespaces settings (idle timeout 30 minutes or less, access to other repositories disabled); see [`docs/preview/codespaces.md`](../preview/codespaces.md).
3. **Acceptance check ([H]):** create one codespace on this branch (2-core); `setup` and `start` finish; the Dagster UI opens on port 3000 after GitHub sign-in, on a PC and if possible a phone; the port is private; the codespace stops after the idle timeout. Report the creation time and anything that failed (`data/local/preview/*.log`).
4. **Watchdog ([H]):** fine-grained token (this repository only; Codespaces read, Codespaces lifecycle admin read and write), environment `codespaces-watchdog` limited to `main` with the secret `CODESPACES_WATCHDOG_TOKEN`, move the workflow to `.github/workflows/`, run it once by hand. Then the agent adds the watchdog check to its scheduled runs.
5. Only if the free quota no longer suffices later: the VM of `stage-2-plan.md`, with spending approval and a domain for the tunnel (D001).
