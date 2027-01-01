# Reviewing in GitHub Codespaces (preview stage 2)

How the founder runs the product of a branch in a codespace and opens its web UI, at no cost within the free quota: the same `morrow-glow up` that users run ([ADR-0019](../adr/0019-one-product-one-command.md)), on a machine that GitHub provides. Design and decision: [ADR-0004](../adr/0004-preview-environment.md), "Amendment 2026-12-13" and "Amendment 2026-12-25". The paid VM of [`stage-2-plan.md`](stage-2-plan.md) stays the option for when the quota no longer suffices.

- Status: 2026-12-26. The founder created the first codespace (2 cores) on `claude/preview-all`: `setup` finished in 57 minutes, the web UI opened on the private forwarded port, and signing in with the token, the pipelines page (first run in progress) and the ontology graph worked.
- What runs: everything `morrow-glow up` starts (web UI, Control Plane, Dagster, RustFS, PostgreSQL, Polaris), on synthetic data only. Only the web UI's port is forwarded.

## Once, before the first codespace (founder)

1. **Billing.** In your account's billing settings, check whether a payment method is on file. Without one, Codespaces use is blocked when the free quota is spent, so nothing can be billed. With one (for example for another GitHub product), set the Codespaces budget to 0 USD and let it stop usage at the limit. Turn on the usage emails at 90% and 100% of the included usage.
2. **Codespaces settings** (`github.com/settings/codespaces`):
   - Default idle timeout: 30 minutes (the default) or less.
   - Access and security: Disabled, so a codespace cannot use your other repositories.
   - Default retention period: the default 30 days is fine for one codespace (about 18 GB, see "Cost guards"); shorter if you prefer.
3. Two-factor authentication on the GitHub account: the forwarded port is protected by your GitHub sign-in.

## Create the codespace

1. On the repository page: **Code → Codespaces → … → New with options**.
2. Branch: a branch **of this repository** (for example the PR's `claude/*` branch). Never create a codespace for a pull request from a fork: its code would run next to a token that can write to this repository.
3. Machine type: **2-core**. Region: the nearest.
4. Wait about an hour the first time (57 minutes in the first codespace, 2026-12-26). On creation the codespace runs `.devcontainer/preview.sh setup`, which builds the `morrow-glow` command from the checkout, and right after it `.devcontainer/preview.sh start`: `morrow-glow up` builds the three images, generates the credentials and the synthetic data and starts every part, then the first start launches one pipeline run. Every later start runs `start` again, with the images already built. Each prints one line per step and writes the details to `data/local/preview/<command>.log`; `tail -f data/local/preview/start.log` in a terminal shows the build while it runs, and keeps the idle timeout from stopping the codespace.
5. Open the **Ports** panel, port **8000 "morrow-glow"**, and open it in the browser. It is private: only you, signed in to GitHub, can open it. **Never change it to public**; a restart makes it private again.
6. Sign in with the access token: run `.devcontainer/preview.sh token` in the codespace's terminal and paste the value into the sign-in page. The browser keeps a session cookie; the token is not needed again until the codespace is rebuilt or the session expires.

Measured on 2 cores and 8 GB outside Codespaces (2026-12-25, empty build cache): the Dagster image 1 min 49 s, the pipeline image 26 s more, the product image 29 min, most of it compiling Open Ontologies. Since ADR-0028 the ontology is compiled in the background after `up` (not measured on 2 cores); the codespace may stop at its idle timeout before it is ready, and the next start goes on. The image pulls and the docker-in-docker install come on top and were not measured.

## Review another branch in the same codespace

Keep one codespace and move it between branches instead of creating a new one for each pull request:

```sh
.devcontainer/preview.sh switch claude/m2-some-branch
```

It fetches the branch from this repository, deletes the stack with its data (synthetic only; the credentials stay), checks the branch out and runs `setup` and `start`. Docker's build cache rebuilds only what the branch changed. It refuses, and changes nothing, when:

- the checkout has uncommitted changes (exit 1): commit or discard them;
- the branch changes `.devcontainer/` (exit 3): rebuild instead (Command Palette **Codespaces: Rebuild Container**, or a new codespace on that branch), and review the `.devcontainer/` change itself first;
- the name is not a valid branch name (exit 2).

## Check and stop

```sh
.devcontainer/preview.sh status   # branch, machine start time, parts, web UI address, disk
```

Stop the codespace when you are done (Command Palette **Codespaces: Stop Current Codespace**, or **github.com/codespaces → … → Stop codespace**). Starting it again runs `start`: the data and run history stay, and no second first run is launched. Delete the codespace when you will not review for a while; a new one starts from `setup` again.

**Idle timeout and the UI:** GitHub counts typing, mouse and terminal input/output in the codespace as activity, not traffic on a forwarded port. Looking at the web UI alone for longer than the idle timeout lets the codespace stop. For a long review, raise the timeout for that codespace, or come back to the editor now and then.

## Cost guards

| Guard | Effect |
|---|---|
| No payment method, or a 0 USD Codespaces budget | Use ends when the free quota (120 core-hours and 15 GB-months a month; 60 hours on 2 cores) is spent; nothing is billed |
| Idle timeout (default 30 minutes) | A codespace without editor or terminal activity stops. The scripts write their output to log files, not to a terminal, so the stack itself does not keep it running |
| Maximum lifetime (12 hours, GitHub) | A codespace stops after 12 hours whatever the timeout |
| Watchdog (below), after you enable it | Every 30 minutes it stops a codespace of this repository that has been running longer than 180 minutes |
| One codespace, reused | About 18 GB of storage: dev container image 2.4 GB, the stack's images about 4.9 GB (three built, four pulled), Docker's build cache 10.8 GB (measured outside Codespaces). Kept for a whole month that is more than the 15 GB-months; delete the codespace when a review round is done, or run `docker builder prune -af` in it (frees the cache; the next `switch` then rebuilds for about 30 minutes) |
| Retention (default 30 days) | A stopped codespace is deleted after the retention period |
| 2-core machine | A 4-core machine would halve the free hours. The first image build fills the 8 GB of memory, page cache included, and still succeeds; the agent re-measures at each milestone gate and reports before the stack outgrows 2 cores |

## Security rules

- Create codespaces only on branches of this repository. `switch` fetches branches of this repository only.
- The codespace holds a `GITHUB_TOKEN` that can read and write this repository, and the checked-out branch's scripts run next to it. Branch protection on `main` is what keeps it from changing `main`. The stack's containers do not receive the token (checked on 2026-12-13 with a canary value, before the product image; not re-checked).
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

Verified by the agent on 2026-12-25, outside Codespaces, with the host's Docker Engine and the codespace's variables set to placeholder values:

- The three images build from an empty cache within 2 cores and 8 GB (times above).
- The `morrow-glow` command builds as one static binary (1.7 MB, `control-plane/Dockerfile`, target `cli`), which runs on any Linux.
- `setup` then `start` build the command and the images, start every part and launch the first pipeline run; the web UI answers on `127.0.0.1:8000`, also for a request whose `Host` header is the codespace's forwarding host, and refuses other hosts.

Verified by the founder on 2026-12-26 in a codespace: the docker-in-docker feature, creation in 57 minutes (most of it the image builds; the step lines show nothing while a step runs, so a terminal running `tail -f` on the log keeps the idle timeout from stopping the codespace), the private port, sign-in with the token and the session behind GitHub's forwarding.

Not verified: use from a phone browser, the idle timeout with the stack running; the watchdog against the real API (the agent's GitHub access cannot read codespaces).

The earlier checks of 2026-12-13 (the Dagster UI on port 3000, `switch` and its refusals, the canary token) were made on the layout before ADR-0019 and are kept in the progress records.

## Updates

The agent checks the pinned image, feature and uv monthly and at each milestone gate. An update changes `.devcontainer/`, so it comes as a pull request for your review, and the codespace is rebuilt after it is merged.
