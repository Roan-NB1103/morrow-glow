#!/usr/bin/env python3
"""Check config/defaults.env against its rules (ADR-0022).

config/defaults.env holds the values several languages share, each with the
comment that says what it is and where it comes from. The builds render it:
crates/defaults/build.rs into Rust constants, apps/web/scripts/defaults.ts
into a TypeScript module (both with that comment as doc comment, shown on
hover); Compose and shell read the file itself, and Python in the containers
gets the values as environment variables. Nothing generated is committed, so
editing a value is all it takes.

This tool checks the rules the renderers do not:
  * every key matches MG_[A-Z0-9_]+ and appears once;
  * the last word of a key is a known unit or kind (UNITS below);
  * every key has a description line and a line starting "Source:";
  * a numeric unit has a whole-number value within the range of its type;
  * no key names a secret (SECRET_WORDS below).

Usage: python3 tools/defaults.py check   (for pre-commit)
Exit codes: 0 ok, 1 a problem, 2 could not run. Standard library only.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "config" / "defaults.env"
SOURCE_NAME = "config/defaults.env"

# Largest values of the Rust types (u16::MAX and so on), and of a share per mille.
U16_MAX = 2**16 - 1
U32_MAX = 2**32 - 1
U64_MAX = 2**64 - 1
PER_MILLE_MAX = 1000
# Exit status for a usage error or a run that could not start (as Rust's EXIT_USAGE).
EXIT_USAGE = 2

# Unit or kind (last word of a key) -> Rust type and the largest value it holds;
# None means a text value. Kept equal to UNITS in crates/defaults/build.rs;
# the text units also to TEXT_UNITS in apps/web/scripts/defaults.ts (tests/test_defaults.py).
UNITS: dict[str, tuple[str, int | None]] = {
    "PORT": ("u16", U16_MAX),
    "UID": ("u32", U32_MAX),
    "GID": ("u32", U32_MAX),
    "SECONDS": ("u64", U64_MAX),
    "MILLISECONDS": ("u64", U64_MAX),
    "BYTES": ("u64", U64_MAX),
    "COUNT": ("u64", U64_MAX),
    "PER_MILLE": ("u16", PER_MILLE_MAX),
    "CHARS": ("usize", U32_MAX),  # usize is at least 32 bits on the targets we build
    "IMAGE": ("&str", None),
    "NAMES": ("&str", None),  # a comma-separated list of names, no spaces (shell sources the file)
    "REGION": ("&str", None),  # an S3 region name
}
SECRET_WORDS = ("PASSWORD", "SECRET", "TOKEN", "CREDENTIAL", "PRIVATE")
KEY = re.compile(r"^MG_[A-Z0-9_]+$")
# A NAMES value: lowercase names, comma-separated, no spaces (shell sources the file unquoted).
NAME_LIST = re.compile(r"[a-z][a-z0-9_]*(,[a-z][a-z0-9_]*)*")
# A REGION value: what the Control Plane's object store client accepts, with the length limit of
# the Bronze ingestion's region field (demo/ingestion/ingest.py).
REGION_NAME = re.compile(r"[a-z0-9-]{1,32}")


@dataclass(frozen=True)
class Value:
    key: str
    value: str
    description: tuple[str, ...]
    line: int

    @property
    def name(self) -> str:
        return self.key.removeprefix("MG_")

    @property
    def unit(self) -> str:
        return next(u for u in UNITS if self.key.endswith("_" + u))

    @property
    def numeric(self) -> bool:
        return UNITS[self.unit][1] is not None


def parse(text: str) -> tuple[list[Value], list[str]]:
    """The values of the file and the problems found in it."""
    values: list[Value] = []
    problems: list[str] = []
    comment: list[str] = []
    seen: set[str] = set()
    for number, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if not line:
            comment = []
            continue
        if line.startswith("##"):
            comment = []
            continue
        if line.startswith("#"):
            comment.append(line.lstrip("#").strip())
            continue
        key, sep, value = line.partition("=")
        where = f"{SOURCE_NAME}:{number}"
        if not sep or not KEY.match(key):
            problems.append(f"{where}: expected MG_NAME=VALUE")
            comment = []
            continue
        if key in seen:
            problems.append(f"{where}: {key} appears twice")
        seen.add(key)
        if any(word in key for word in SECRET_WORDS):
            problems.append(f"{where}: {key} looks like a secret; secrets do not belong here")
        unit = next((u for u in UNITS if key.endswith("_" + u)), None)
        if unit is None:
            problems.append(f"{where}: {key} must end with a unit or kind: {', '.join(UNITS)}")
        elif UNITS[unit][1] is not None:
            if not value.isdigit() or int(value) > UNITS[unit][1]:
                problems.append(f"{where}: {key}={value} is not a whole number up to {UNITS[unit][1]}")
        elif unit == "NAMES" and not NAME_LIST.fullmatch(value):
            problems.append(f"{where}: {key}={value} is not a comma-separated list of lowercase names")
        elif unit == "REGION" and not REGION_NAME.fullmatch(value):
            problems.append(f"{where}: {key}={value} is not a region name (1 to 32 lowercase letters, digits, '-')")
        if not any(c.startswith("Source:") for c in comment):
            problems.append(f"{where}: {key} has no comment line starting 'Source:'")
        if not any(not c.startswith("Source:") for c in comment):
            problems.append(f"{where}: {key} has no description line")
        if unit is not None:
            values.append(Value(key, value, tuple(comment), number))
        comment = []
    return values, problems


def main(argv: list[str]) -> int:
    if argv[1:] != ["check"]:
        print("usage: python3 tools/defaults.py check", file=sys.stderr)
        return EXIT_USAGE
    try:
        text = SOURCE.read_text(encoding="utf-8")
    except OSError as error:
        print(f"defaults: {error}", file=sys.stderr)
        return EXIT_USAGE
    values, problems = parse(text)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    print(f"defaults: {len(values)} values follow the rules")
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv))
