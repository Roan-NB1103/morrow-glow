# 2026-12-23: one command starts the application frame

- **What:** `tools/frame/start.sh` builds what is missing and starts the Control Plane on `127.0.0.1:8090` and the web UI on `127.0.0.1:8000`. Without arguments it shows sample runs laid out from the connectors' committed demo fixtures, the same layout as the Control Plane's tests; `MG_DBT_RUNS` and `MG_DLT_RUNS` point it at exported Playground runs instead. Ctrl-C stops both and removes its temporary directory.
- **Why:** the 5-day frame plan (re-plan 2026-12-22) asks for a one-command start, so the founder can open the screens without the Docker Playground.
- **Safety:** both processes bind loopback only; `APP_KEY` is generated for each start and passed only to the web process's environment, never printed or written; a busy port stops the start instead of silently attaching to something else.
- **Evidence:** from a fresh worktree (no `node_modules`, no build output): ready in one command, `/overview` answers 200 with the sample dbt run (116 tests passed); a second start is refused ("port 8090 on 127.0.0.1 is in use"); SIGTERM and a real Ctrl-C (in a pseudo-terminal) stop both servers and remove the temporary directory.
- **Limits:** bash on Linux or macOS (only POSIX `mktemp`, `touch -t`, `cp -R` besides cargo, npm and curl); tested on Linux only; no Windows script.
- **PR:** see the pull request that adds this file.
