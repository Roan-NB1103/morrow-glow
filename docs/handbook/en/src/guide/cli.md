# Command line reference

You start, stop and check morrow-glow on the command line, inside your clone of the repository.

```sh
cargo run -q -p morrow-glow-cli -- <command>
```

Below this is written as `morrow-glow <command>`.

| Command | What it does |
|---|---|
| `up` | Installs what is missing, and starts all services |
| `token` | Prints the access token for signing in |
| `status` | Shows the state of each service. The exit code is 1 if one is stopped or unhealthy |
| `down` | Stops all services. Data and credentials are kept |
| `doctor` | Checks the configuration of the running environment |
| `extract dbt` / `extract dlt` | Extracts metadata from dbt or dlt runs (for developers) |

## `up`

The first time, it asks what to install.

```text
Edition
  1  Light  Docker Compose on this computer
  2  Full   Light and Kubernetes (planned for v2.0.0)
Choose [1]:

Light
  1  Full install (suggested): every feature
  2  Select features
Choose [1]:
```

**Select features** asks for each of these.

| Feature | What it is | Without it |
|---|---|---|
| Metrics | Defining metrics and drawing charts | **Metrics** in the menu is disabled |
| Ontology (preview) | The business meaning of tables | **Ontology** in the menu is disabled |

It then shows the disk space and time needed. Enter `y` to start.

### How long it takes

| | Time |
|---|---|
| First start, until the web UI opens | About 6 minutes, plus the download of the service images |
| Ontology, in the background | About 11 minutes more |
| Later starts | About 10 seconds while it is running, about 1 minute after `down` |

These times are estimates from measurements with 4 processors. You can use everything except the ontology while it is being installed; the corner of each screen shows the progress. If you stop it with `down`, the next `up` continues.

One progress bar shows how far the installation is. The full log is in `data/local/up.log`, and the ontology's in `data/local/ontology.log`.

If images were already built, only what changed is built again.

### Options

| Option | What it does |
|---|---|
| `--select` | Asks again, to add or change features |
| `--with <features>` | Chooses the features on the command line: `all`, `none`, or a list such as `metrics,ontology` |
| `--yes` | Asks nothing, and takes your last choice (the first time: every feature) |
| `--rebuild` | Builds the images from the beginning (not the ontology) |

You can run it as often as you like. Existing credentials and data are kept.

### Environment variables

| Variable | Meaning |
|---|---|
| `MG_WEB_PORT` | The port of the web UI (default: 8000) |
| `COMPOSE_PROJECT_NAME` | The name of the Docker Compose project (default: `morrow-glow`) |

If another application uses port 8000:

```sh
MG_WEB_PORT=8080 cargo run -q -p morrow-glow-cli -- up
```

## `doctor`

Checks published ports, health checks, the handling of credentials and more. Each check says `ok`, `warn`, `FAIL` or `skip`.

| Exit code | Meaning |
|---|---|
| 0 | No problems |
| 1 | At least one check failed |
| 2 | The command was wrong |

It does not check memory or disk space before a start.

## Delete the data

`down` does not delete data. The command line cannot delete everything and start over yet. Developers can use the script `deployments/compose/scripts/reset.sh`: without options it lists what it would delete, and `--yes` deletes it. Deleted data cannot be recovered without a backup.

More for developers: [apps/cli/README.md](https://github.com/Roan-NB1103/morrow-glow/blob/main/apps/cli/README.md)
