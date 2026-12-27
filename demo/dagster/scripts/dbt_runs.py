#!/usr/bin/env python3
"""The dbt run directories in the dbt-runs volume (ADR-0014, decision 6).

dagster-dbt gives every dbt invocation its own target directory under
DBT_TARGET_PATH (compose.dagster.yaml): DIR/<op name>-<run id[:7]>-<random[:7]>,
holding dbt's manifest, run results, log and compiled SQL. Run in the code
location's container by scripts/dagster.sh:

  dbt_runs.py prune [--keep N] [--dry-run] DIR
      Keep the newest N run directories (by modification time; default 50),
      remove the others. Prints one JSON object: kept, removed, ignored.
  dbt_runs.py tar DIR
      Write a tar archive to stdout with the two files of each run directory
      that the metadata extractor reads, manifest.json and run_results.json
      (where present). dbt's log and the compiled SQL are left out.

Only directories directly in DIR with a run directory's name are counted,
removed or archived; anything else is left alone and reported as ignored.
Symbolic links are never followed. Exit status 0, 2 on a usage error or an
unusable DIR.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import sys
import tarfile
from pathlib import Path
from typing import IO

# Exit status for a usage error or a run that could not start (as Rust's EXIT_USAGE).
EXIT_USAGE = 2
# Indentation of printed JSON, for people to read.
JSON_INDENT = 2

def _shared_default(key: str) -> int:
    """A whole-number value of config/defaults.env (ADR-0022), from the nearest
    config/defaults.env above this file: the repository, or /opt/morrow-glow
    in the pipeline image. Rust reads the same value through morrow-glow-defaults."""
    for parent in Path(__file__).resolve().parents:
        path = parent / "config" / "defaults.env"
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                name, sep, value = line.partition("=")
                if sep and name == key:
                    return int(value)
            raise LookupError(f"{path}: no {key}")
    raise FileNotFoundError(f"no config/defaults.env above {__file__}")


# <op name>-<run id prefix>-<random prefix>, as the Control Plane reads it too.
OP_NAME_MAX_CHARS = _shared_default("MG_DBT_OP_NAME_MAX_CHARS")
HEX_CHARS = _shared_default("MG_DBT_RUN_DIR_HEX_CHARS")
RUN_DIR = re.compile(
    rf"[A-Za-z0-9_]{{1,{OP_NAME_MAX_CHARS}}}-[0-9a-f]{{{HEX_CHARS}}}-[0-9a-f]{{{HEX_CHARS}}}"
)
ARTIFACTS = ("manifest.json", "run_results.json")
DEFAULT_KEEP = 50
MAX_KEEP = 10_000


class Unusable(Exception):
    """DIR cannot be used."""


def scan(root: Path) -> tuple[list[tuple[int, str]], list[str]]:
    """Run directories as (modification time in ns, name), newest first, and
    the names of all other entries."""
    try:
        if not stat.S_ISDIR(os.lstat(root).st_mode):
            raise Unusable(f"{root} is not a directory")
        entries = list(os.scandir(root))
    except OSError as e:
        raise Unusable(f"{root}: {e.strerror}") from None
    runs: list[tuple[int, str]] = []
    ignored: list[str] = []
    for entry in entries:
        if RUN_DIR.fullmatch(entry.name) and entry.is_dir(follow_symlinks=False):
            runs.append((entry.stat(follow_symlinks=False).st_mtime_ns, entry.name))
        else:
            ignored.append(entry.name)
    # Newest first; at the same time, by name, so the order is always the same.
    runs.sort(key=lambda r: (-r[0], r[1]))
    return runs, sorted(ignored)


def prune(root: Path, keep: int, dry_run: bool = False) -> dict[str, object]:
    runs, ignored = scan(root)
    removed = sorted(name for _, name in runs[keep:])
    if not dry_run:
        for name in removed:
            # Removes the directory's contents without following links in it.
            shutil.rmtree(root / name)
    return {"kept": min(keep, len(runs)), "removed": removed, "ignored": ignored, "dry_run": dry_run}


def write_tar(root: Path, out: IO[bytes]) -> int:
    """Archive the extractor's files of every run directory; returns their count."""
    runs, _ = scan(root)
    count = 0
    with tarfile.open(fileobj=out, mode="w|") as archive:
        for _, name in sorted(runs, key=lambda r: r[1]):
            for artifact in ARTIFACTS:
                handle = open_regular(root, name, artifact)
                if handle is None:
                    continue
                with handle:
                    info = os.fstat(handle.fileno())
                    member = tarfile.TarInfo(f"{name}/{artifact}")
                    member.size = info.st_size
                    member.mtime = int(info.st_mtime)
                    member.mode = 0o644
                    archive.addfile(member, handle)
                count += 1
    return count


def open_regular(root: Path, name: str, artifact: str) -> IO[bytes] | None:
    """Open root/name/artifact if it is a regular file, following no link at
    either level and never blocking (a FIFO is skipped, not read)."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        dir_fd = os.open(root / name, flags | os.O_DIRECTORY)
    except OSError:
        return None
    try:
        fd = os.open(artifact, flags | os.O_NONBLOCK, dir_fd=dir_fd)
    except OSError:
        return None
    finally:
        os.close(dir_fd)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        return None
    return os.fdopen(fd, "rb")


def keep_count(text: str) -> int:
    value = int(text)
    if not 1 <= value <= MAX_KEEP:
        raise argparse.ArgumentTypeError(f"must be between 1 and {MAX_KEEP}")
    return value


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="dbt_runs.py", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("prune", help="keep the newest run directories, remove the others")
    p.add_argument("--keep", type=keep_count, default=DEFAULT_KEEP)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("dir", type=Path)
    t = commands.add_parser("tar", help="archive manifest.json and run_results.json of each run")
    t.add_argument("dir", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "prune":
            print(json.dumps(prune(args.dir, args.keep, args.dry_run), indent=JSON_INDENT))
        else:
            count = write_tar(args.dir, sys.stdout.buffer)
            print(f"{count} file(s) archived", file=sys.stderr)
    except Unusable as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_USAGE
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
