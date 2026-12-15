# Reviewing in GitHub Codespaces (preview stage 2)

How the founder runs the live stack of a branch in a codespace and opens the Dagster UI, at no cost within the free quota. Design and decision: [ADR-0004](../adr/0004-preview-environment.md), "Amendment 2026-12-13". The paid VM of [`stage-2-plan.md`](stage-2-plan.md) stays the option for when the quota no longer suffices.

- Status: 2026-12-13. The configuration (`.devcontainer/`) was verified by the agent with the same pinned image outside Codespaces ("What was verified" below). **Codespaces itself has not been tried yet**: the first codespace is the founder's acceptance check.
- What runs: the Playground (RustFS, PostgreSQL, Polaris), the Bronze ingestion (dlt), dbt and Dagster with its read-only webserver, on synthetic data only.

## Once, before the first codespace (founder)

1. **Billing.** In your account's billing settings, check whether a payment method is on file. Without one, Codespaces use is blocked when the free quota is spent, so nothing can be billed. With one (for example for another GitHub product), set the Codespaces budget to 0 USD and let it stop usage at the limit. Turn on the usage emails at 90% and 100% of the included usage.
2. **Codespaces settings** (`github.com/settings/codespaces`):
   - Default idle timeout: 30 minutes (the default) or less.
   - Access and security: Disabled, so a codespace cannot use your other repositories.
   - Default retention period: the default 30 days is fine for one codespace (about 8 GB, see "Cost guards"); shorter if you prefer.
3. Two-factor authentication on the GitHub account: the forwarded port is protected by your GitHub sign-in.

## Create the codespace

1. On the repository page: **Code → Codespaces → … → New with options**.
2. Branch: a branch **of this repository** (for example the PR's `claude/*` branch). Never create a codespace for a pull request from a fork: its code would run next to a token that can write to this repository.
3. Machine type: **2-core**. Region: the nearest.
4. Wait. On creation the codespace runs `.devcontainer/preview.sh setup` (packages checked against their hashes, generated credentials, synthetic data), then at every start `.devcontainer/preview.sh start` (stack, Bronze, Dagster; on the first start also one run of every asset). Each prints one line per step and writes the details to `data/local/preview/<command>.log`.
5. Open the **Ports** panel, port **3000 "Dagster UI (read-only)"**, and open it in the browser. It is private: only you, signed in to GitHub, can open it. **Never change it to public**; a restart makes it private again.

The first creation pulls the image (2.4 GB), installs Docker and the packages and pulls the stack's images (3.2 GB); its duration was not measured. Measured with warm caches outside Codespaces: `setup` 9–19 s, first `start` 1 min 47 s, a later `start` 41 s, `switch` 1 min 49 s, the first run of every asset about 15 s.

## Review another branch in the same codespace

Keep one codespace and move it between branches instead of creating a new one for each pull request:

```sh
.devcontainer/preview.sh switch claude/m2-some-branch
```

It fetches the branch from this repository, deletes the stack with its data (synthetic only), checks the branch out, runs `setup` (reinstalling only packages whose inputs changed) and `start`. It refuses, and changes nothing, when:

- the checkout has uncommitted changes (exit 1): commit or discard them;
- the branch changes `.devcontainer/` (exit 3): rebuild instead (Command Palette **Codespaces: Rebuild Container**, or a new codespace on that branch), and review the `.devcontainer/` change itself first;
- the name is not a valid branch name (exit 2).

## Check and stop

```sh
.devcontainer/preview.sh status   # branch, machine start time, services, UI, disk
```

Stop the codespace when you are done (Command Palette **Codespaces: Stop Current Codespace**, or **github.com/codespaces → … → Stop codespace**). Starting it again runs `start`: the data and run history stay, and no second first run is launched. Delete the codespace when you will not review for a while; a new one starts from `setup` again.

**Idle timeout and the UI:** GitHub counts typing, mouse and terminal input/output in the codespace as activity, not traffic on a forwarded port. Looking at the Dagster UI alone for longer than the idle timeout lets the codespace stop. For a long review, raise the timeout for that codespace, or come back to the editor now and then.

## Cost guards

| Guard | Effect |
|---|---|
| No payment method, or a 0 USD Codespaces budget | Use ends when the free quota (120 core-hours and 15 GB-months a month; 60 hours on 2 cores) is spent; nothing is billed |
| Idle timeout (default 30 minutes) | A codespace without editor or terminal activity stops. The scripts write their output to log files, not to a terminal, so the stack itself does not keep it running |
| Maximum lifetime (12 hours, GitHub) | A codespace stops after 12 hours whatever the timeout |
| Watchdog (below), after you enable it | Every 30 minutes it stops a codespace of this repository that has been running longer than 180 minutes |
| One codespace, reused | About 8 GB of storage: image 2.4 GB, stack images 3.2 GB, packages and data 1.3 GB, package cache 1.0 GB (measured outside Codespaces). The custom image counts toward storage; two codespaces kept all month would exceed 15 GB-months |
| Retention (default 30 days) | A stopped codespace is deleted after the retention period |
| 2-core machine | A 4-core machine would halve the free hours; the agent re-measures the stack at each milestone gate and reports before it outgrows 2 cores |

## Security rules

- Create codespaces only on branches of this repository. `switch` fetches branches of this repository only.
- The codespace holds a `GITHUB_TOKEN` that can read and write this repository, and the checked-out branch's scripts run next to it. Branch protection on `main` is what keeps it from changing `main`. The stack's containers do not receive the token (checked with a canary value: absent from all ten containers).
- Never make a port public, and do not enter credentials of other services in the codespace.
- `.devcontainer/` runs automatically in your codespace. It is in `CODEOWNERS`, and every pull request that changes it lists the change under "Human approval required".
- Images and the Docker feature are pinned by digest, Python packages and uv by hash. The editor extensions that the image would add are removed, and VS Code telemetry is set to off in the codespace (not measured).

## Watchdog ([H], founder)

The workflow `.github/workflows-pending/codespaces-watchdog.yml` lists your codespaces of this repository twice an hour, stops each one that has been running for longer than 180 minutes since it last started, and writes a table of all of them to the job summary. It never deletes a codespace and does not check out or run repository code. To enable it:

1. Create a **fine-grained personal access token**: resource owner your account; repository access **only `morrow-glow`**; repository permissions **Codespaces: Read-only** and **Codespaces lifecycle admin: Read and write**, nothing else; an expiry date you will notice (a run fails visibly once the token has expired).
2. **Settings → Environments → New environment** `codespaces-watchdog`; deployment branches: **selected branches, `main` only**; add the token as the environment secret `CODESPACES_WATCHDOG_TOKEN`.
3. Move the file to `.github/workflows/` (agents cannot write there).
4. Run it once by hand (**Actions → codespaces-watchdog → Run workflow**) and check that the summary lists your codespace, or says there is none.
5. Tell the agent: from then on each scheduled run reads the watchdog's latest job log, reports it, and sends a notification when it stopped a codespace or failed.

## What was verified, and what was not

Verified by the agent on 2026-12-13, outside Codespaces: the pinned image run as an unprivileged user (uid 1000) with the host's Docker Engine (29.9.3) instead of the docker-in-docker feature, the repository and a local copy of its remote at the same paths, and a canary `GITHUB_TOKEN`:

- `setup` and `start` succeed; the first run of every asset ends in `SUCCESS`; the UI answers on `127.0.0.1:3000`; `status` reports the services and the UI.
- After the stack's containers are stopped, `start` brings everything back in 41 s without a second first run.
- `switch` to another branch deletes all three volumes, checks out the branch and starts it with a new run history whose run succeeds; it refuses a branch that changes `.devcontainer/` (exit 3) and an invalid name (exit 2) without touching the stack or the checkout.
- The canary token is in none of the stack's ten containers.
- All of the above was repeated after `main` (with the Dagster daemon of #51) was merged into this branch: `start` 1 min 41 s, `switch` 1 min 47 s, both runs `SUCCESS`.
- The watchdog's script passes six tests against a fake `gh` (`.devcontainer/tests/`, also a pre-commit hook): it stops only codespaces past the limit, stops none when there are none, fails without stopping anything on more than 100 codespaces, on a missing token, on a failed stop and on an unexpected response.

Not verified: building the docker-in-docker feature (its package hosts are not reachable from the agent's environment); anything of Codespaces itself (creation time, the private port and its sign-in, use from a phone browser, the idle timeout with the stack running); the watchdog against the real API (the agent's GitHub access cannot read codespaces).

Found while verifying, and fixed in `preview.sh`: the generator writes landing files with mode 0600, which the ingestion container (uid 10010) cannot read when an unprivileged user generated them (the scripts make them world-readable, as the ingestion test does); and `deployments/compose/scripts/reset.sh` cannot remove the Dagster volume (it reads `compose.yaml` only), so `switch` takes the Dagster stack down first. The `reset.sh` behavior also affects use outside Codespaces and is proposed as a separate fix.

## Updates

The agent checks the pinned image, feature and uv monthly and at each milestone gate. An update changes `.devcontainer/`, so it comes as a pull request for your review, and the codespace is rebuilt after it is merged.
