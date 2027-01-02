#!/usr/bin/env python3
"""The dbt docs site of the project, for the web UI (ADR-0031).

Run by the code location (scripts/entry.sh), where dbt's project, its profile
and the models saved in the web UI are:

  dbt_docs.py start       write the site, for at most a minute, so that the
                          container is healthy in time whatever happens
  dbt_docs.py watch       write it if `start` did not, and again after each run
                          and each change of a saved model, until the
                          container stops

`dbt docs generate` compiles the project, which reads the catalog and writes
nothing there. The site goes to MG_DBT_DOCS_DIR, on the volume
that the Control Plane reads, and replaces the one before only when it
is complete. Two things in its index.html are changed: the page's settings move
to a file, so that the web UI can forbid inline scripts, and DuckDB-WASM, which
queries the site's Parquet files in the browser, comes from the web UI instead
of a public CDN.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from dbt_runs import RUN_DIR

# The web UI's own build of DuckDB-WASM (apps/web/resources/js/dbt-docs.ts).
# The page adds "/+esm", a path of its CDN, which the "?" makes a query.
DUCKDB = "/build/dbt-docs.js?"
# Upper bound for one `dbt docs generate`; 3 s measured with the demo's project.
GENERATE_TIMEOUT_SECONDS = 300
# The same while the container starts: with what comes before it, less than the
# start period of its health check (120 s, compose.dagster.yaml).
START_TIMEOUT_SECONDS = 60
# After a failure `watch` tries again after this time, then after twice that,
# and so on up to the longest: the catalog may be back, a model may stay broken.
RETRY_SECONDS = 30
RETRY_MAX_SECONDS = 600
# How often `watch` looks for a change: soon enough after a run that a person
# who opens the page then sees it, and it only reads file times.
WATCH_INTERVAL_SECONDS = 5
# Lines of dbt's output kept in a failure's message.
FAILURE_TAIL_LINES = 15
SETTINGS = re.compile(r"<script>\s*(window\.__DBT_DOCS__ = \{.*?\};)\s*</script>", re.DOTALL)


class DocsError(Exception):
    """dbt failed, or its site is not as this script knows it."""


def without_inline_script(site: Path) -> None:
    """Moves the page's settings from index.html to config.js."""
    index = site / "index.html"
    html = index.read_text(encoding="utf-8")
    found = SETTINGS.findall(html)
    if len(found) != 1:
        raise DocsError(f"index.html has {len(found)} settings scripts, not one: has dbt changed its docs site?")
    (site / "config.js").write_text(found[0] + "\n", encoding="utf-8")
    index.write_text(SETTINGS.sub('<script src="./config.js"></script>', html), encoding="utf-8")


def replace(new: Path, site: Path) -> None:
    """Puts the complete site `new` in the place of `site`."""
    old = site.with_name(site.name + ".old")
    shutil.rmtree(old, ignore_errors=True)
    if site.exists():
        site.rename(old)
    new.rename(site)
    shutil.rmtree(old, ignore_errors=True)


def restore(site: Path) -> None:
    """Takes back the site that a `replace` set aside before it was stopped."""
    old = site.with_name(site.name + ".old")
    if old.exists() and not site.exists():
        old.rename(site)


def generate(dbt: str, project: Path, site: Path, timeout: int = GENERATE_TIMEOUT_SECONDS) -> None:
    new = site.with_name(site.name + ".new")
    shutil.rmtree(new, ignore_errors=True)
    # A target directory of its own: dbt parse and the runs use others.
    target = project.parent / "dbt-docs-target"
    command = [dbt, "docs", "generate", "--target-path", str(target), "--output-dir", str(new)]
    try:
        result = subprocess.run(
            [*command, "--duckdb-cdn-base", DUCKDB],
            cwd=project,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DocsError(str(error)) from error
    if result.returncode != 0:
        raise DocsError("\n".join(result.stdout.splitlines()[-FAILURE_TAIL_LINES:]))
    without_inline_script(new)
    replace(new, site)


def state(project: Path, runs: Path) -> tuple[int, tuple[tuple[str, int], ...]]:
    """What the site depends on and can change while the container runs: when
    the newest run ended, and the saved models that `dbt parse` installed."""
    ended = [0]
    for run in runs.iterdir():
        if RUN_DIR.fullmatch(run.name):
            try:
                ended.append((run / "run_results.json").stat().st_mtime_ns)
            except FileNotFoundError:
                continue  # still running, or removed by the retention
    models = []
    for file in sorted((project / "models" / "custom").rglob("*")):
        try:
            models.append((str(file), file.stat().st_mtime_ns))
        except FileNotFoundError:
            continue  # being installed again
    return max(ended), tuple(models)


class Watch:
    """What `watch` has seen, and when it tries again after a failure."""

    def __init__(self, seen: object) -> None:
        self.seen, self.wait, self.again = seen, RETRY_SECONDS, 0.0

    def due(self, now: object, clock: float) -> bool:
        return now != self.seen or (self.again > 0 and clock >= self.again)

    def tried(self, now: object, clock: float, worked: bool) -> None:
        if now != self.seen or worked:
            self.wait = RETRY_SECONDS
        # Taken before the attempt: what changes meanwhile counts as new.
        self.seen = now
        self.again = 0.0 if worked else clock + self.wait
        if not worked:
            self.wait = min(self.wait * 2, RETRY_MAX_SECONDS)  # twice as long


def main(argv: list[str]) -> int:
    if argv not in (["start"], ["watch"]):
        print(__doc__, file=sys.stderr)
        return 2  # usage
    project, runs = Path(os.environ["MG_DBT_PROJECT_DIR"]), Path(os.environ["DBT_TARGET_PATH"])
    site = Path(os.environ["MG_DBT_DOCS_DIR"])
    # In the container's memory: its presence says that `start` worked.
    done = project.parent / "dbt-docs-started"

    def attempt(timeout: int) -> bool:
        try:
            generate(os.environ["MG_DBT_EXECUTABLE"], project, site, timeout)
        except (DocsError, OSError) as error:
            print(f"warning: the dbt docs were not generated: {error}", file=sys.stderr, flush=True)
            return False
        return True

    if argv == ["start"]:
        restore(site)
        if not attempt(START_TIMEOUT_SECONDS):
            return 1
        done.touch()
        return 0
    # Without a first site nothing was seen, so the first look is a change.
    watch = Watch(state(project, runs) if done.exists() else None)
    while True:
        try:
            now = state(project, runs)
        except OSError:
            now = watch.seen  # a directory is being replaced: look again
        clock = time.monotonic()
        if watch.due(now, clock):
            watch.tried(now, clock, attempt(GENERATE_TIMEOUT_SECONDS))
        time.sleep(WATCH_INTERVAL_SECONDS)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
