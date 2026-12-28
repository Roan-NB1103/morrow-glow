#!/usr/bin/env python3
"""Find bare numbers in the project's code (refactor R0, ADR-0022).

A bare number is a numeric literal in code that is neither 0 nor 1, not part
of a named constant's definition, and not covered by one of the exceptions
below. Each one should become a named constant with its unit, or a value in
config/defaults.env when several languages share it.

Exceptions (not reported):
  * 0, 1 and negative one; comments; in Rust, Python and TypeScript, string
    contents and array indexes (ruff PLR2004 ignores 0, 1 and -1;
    ESLint no-magic-numbers has ignore and ignoreArrayIndexes options);
    in shell and Compose, versions, dates, times, digests, IPv4 addresses,
    hexadecimal values, file descriptors, exit statuses and file modes;
  * HTTP status codes next to a word that names them, and file modes;
  * an image tag that is a single number (`image: redis:8`, `FROM node:22@sha256:...`):
    a version, like `18.7`, that an upgrade may write in that form;
  * in shell, Compose and Dockerfiles, a number that ends a hyphenated name
    (`scram-sha-256`, `utf-8`); Compose files get the shell rules too, since
    their commands are shell;
  * a line with a comment at its end that explains the number: a value
    used once is written where it is used (AGENTS.md section 5);
  * in TypeScript, a number that is the whole value of a named JSX attribute
    or object property (`strokeWidth={2}`, `margin={{ left: 8 }}`): the name
    says what it is, as a CSS declaration does; and the number of a Tailwind
    class (`size-2`, `max-w-64`), a step of the design scale;
  * the definition of a named constant or type, all its lines: `const`,
    `static`, Rust `type`, `readonly`,
    an UPPER_CASE assignment in shell, Python or env files;
  * files and lines listed in tools/magic_numbers_allow.toml, each with its
    reason (for example the round constants of SHA-256, FIPS 180-4).

Files scanned: shell, Compose, Dockerfiles, Rust, Python, TypeScript; not
tests, fixtures, golden files, docs, spikes, lockfiles or generated files.

Usage:
  python3 tools/magic_numbers.py report [--by-file]   list findings
  python3 tools/magic_numbers.py check                exit 1 on any finding
                                                      (pre-commit runs it on every commit)

Exit codes: 0 no findings (or report printed), 1 findings in check mode,
2 could not run. Standard library only; Python 3.11+ (tomllib).
"""

from __future__ import annotations

import re
import subprocess
import sys
import tomllib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOW_FILE = ROOT / "tools" / "magic_numbers_allow.toml"

LANGUAGES = {
    "shell": re.compile(r"\.sh$|(^|/)scripts/[^/.]+$"),
    "compose": re.compile(r"(^|/)compose[^/]*\.ya?ml$"),
    "dockerfile": re.compile(r"(^|/)Dockerfile$"),
    "rust": re.compile(r"\.rs$"),
    "python": re.compile(r"\.py$"),
    "typescript": re.compile(r"\.(ts|tsx)$"),
}
SKIP_PATH = re.compile(
    r"(^|/)(docs|spikes|tests?|fixtures|samples|golden|generated|node_modules|target)/"
    r"|(^|/)test_[^/]*$|[_-]test\.[a-z]+$|\.d\.ts$|(^|/)vendor/"
)
COMMENT_PREFIX = {
    "shell": ("#",), "compose": ("#",), "dockerfile": ("#",), "python": ("#",),
    "rust": ("//", "/*", "*"), "typescript": ("//", "/*", "*"),
}
CONSTANT_DEFINITION = re.compile(
    r"^\s*(pub(\([a-z]+\))?\s+)?(const|static|type)\s"      # Rust
    r"|^\s*(export\s+)?const\s+[A-Z][A-Z0-9_]*\s*[:=]"       # TypeScript
    r"|^\s*(readonly\s+|declare\s+-r\s+|export\s+)?[A-Z][A-Z0-9_]*=" # shell, env
    r"|^\s*[A-Z][A-Z0-9_]*\s*(:\s*[\w\[\], ]+)?\s*="         # Python
)
# Text that contains digits but is not a bare number.
NOT_NUMBERS = re.compile(
    r"(?<=[\[!^A-Za-z-])[A-Za-z]*\d-\d(?![\d-])" # ranges in a character class ([0-9], [A-Za-z0-9])
    r"|\b\d+\.\d+(\.\d+)*([-+][\w.]+)?\b"     # versions, decimals
    r"|(?:\bimage:\s*|\bFROM\s+(?:--platform=\S+\s+)?)[\"']?[\w./-]+:\d+(?![\d.])" # an image tag that is one number (node:22)
    r"|\b\d{4}-\d{2}-\d{2}(T[\d:.]+Z?)?\b"   # dates
    r"|\b\d{1,2}:\d{2}(:\d{2})?\b"           # times
    r"|\b(sha256:)?[0-9a-f]{12,}\b"          # digests
    r"|\b0x[0-9a-fA-F_]+\b"                  # hexadecimal
    r"|\b\d+(\.\d+){3}(/\d+)?\b"             # IPv4
    r"|\b[A-Za-z_]+\d+[A-Za-z_\d]*\b"        # identifiers with digits (sha256, u64, h2)
)
# Digits, with "_" between groups as Rust, Python and TypeScript allow (5_000).
NUMBER = re.compile(r"(?<![\w.$])(\d(?:_?\d)*)(?![\w.])")
OPENING, CLOSING = "([{", ")]}"
# Shell syntax whose numbers are file descriptors, exit statuses, modes or
# the number of arguments a command takes.
SHELL_SYNTAX = re.compile(
    r"\d*[<>]&\d|\b\d>>?|&>|\b(exit|return|shift)\s+\d+\b"
    r"|\b(chmod|umask|install\s+-m)\s+-?\w*\s*0?[0-7]{3,4}\b|\bmkdir\s+(-p\s+)?-m\s*0?[0-7]{3,4}\b"
    r"|\$#\s+-(eq|ne|lt|le|gt|ge)\s+\d+\b|\$\{?\d\}?|\$#"
)
# HTTP status codes next to a word that names them (RFC 9110).
HTTP_STATUS = re.compile(r"(?i)(status|code|http|abort)\S{0,24}?\s*(==|!=|=|-eq|-ne|:|\()?\s*['\"]?[1-5]\d\d\b")
# File modes written as octal literals (0o600, 0400) in any language.
OCTAL_MODE = re.compile(r"\b0o?[0-7]{3,4}\b")
DOCSTRING_QUOTES = ('"'*3, "'"*3)
PROGRAMMING = ("rust", "python", "typescript")
ARRAY_INDEX = re.compile(r"\[\s*(\w+\s*[-+]\s*)?\d+\s*\]")
# `name={2}` or `name: 2` followed by `}` or `,`; `a ? 2 : 3` is not one
# (prettier writes a property as `name: value`, a conditional with spaces).
HYPHENATED_NAME = re.compile(r"\b[A-Za-z]+(?:-[A-Za-z]+)*-\d+\b(?!-\d)")  # not a date (demo-2026-12-13)
UTILITY_CLASS = re.compile(r"\b[a-z]+(?:-[a-z]+)*-\d+\b")
NAMED_VALUE = re.compile(r"\b[A-Za-z_]\w*(?:=\{\s*|:\s*)-?\d[\d_]*(?:\.\d+)?(?=\s*[},])")
QUOTED = re.compile(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'")
# A Rust test module, by convention the last item of its file: test code,
# like the files under tests/.
RUST_TEST_MODULE = "#[cfg(test)]"
# Characters of a finding's line shown in the report.
MAX_SHOWN_CHARS = 120
# Exit status for a usage error or a run that could not start (as Rust's EXIT_USAGE).
EXIT_USAGE = 2
# What to do about a finding, printed when check fails (ADR-0022 decisions 6 and 7).
FIX_HINT = (
    "magic_numbers: give each value a name with its unit (in config/defaults.env when several "
    "files or languages share it), or, for a value used once, a comment at the end of its line "
    "that says what it is; a published algorithm's constants go in tools/magic_numbers_allow.toml "
    "with a reason (ADR-0022)"
)


def open_quotes(code: str) -> int:
    """Unescaped double quotes in a line of Rust, char literals aside."""
    return re.sub(r"\\.", "", code).replace("'\"'", "").count('"')


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    value: str
    text: str


def language(path: str) -> str | None:
    if SKIP_PATH.search(path):
        return None
    return next((name for name, pattern in LANGUAGES.items() if pattern.search(path)), None)


def load_allow() -> tuple[set[str], set[tuple[str, int]]]:
    """Files and (file, line) pairs that are exceptions, each with a reason."""
    if not ALLOW_FILE.exists():
        return set(), set()
    data = tomllib.loads(ALLOW_FILE.read_text(encoding="utf-8"))
    files, lines = set(), set()
    for entry in data.get("file", []):
        if not entry.get("reason"):
            raise ValueError(f"{ALLOW_FILE.name}: file {entry.get('path')} has no reason")
        files.add(entry["path"])
    for entry in data.get("line", []):
        if not entry.get("reason"):
            raise ValueError(f"{ALLOW_FILE.name}: line {entry.get('path')}:{entry.get('line')} has no reason")
        lines.add((entry["path"], int(entry["line"])))
    return files, lines


def scan_text(path: str, text: str, lang: str) -> list[Finding]:
    found = []
    in_docstring = False
    in_string = False
    definition_depth = 0  # open brackets of a named constant that spans lines
    for number, raw in enumerate(text.split("\n"), start=1):
        stripped = raw.strip()
        if lang == "rust":
            if raw.startswith(RUST_TEST_MODULE):
                break
            odd = bool(open_quotes(raw) & 1)
            if in_string:
                # Inside a string that spans lines (a query, a help text).
                in_string = not odd
                continue
            if odd:
                in_string = True
                raw = raw[: raw.rfind('"')]
                stripped = raw.strip()
        quotes = sum(stripped.count(q) for q in DOCSTRING_QUOTES) if lang == "python" else 0
        if lang == "python" and (in_docstring or quotes & 1 or stripped.startswith(DOCSTRING_QUOTES)):
            # A docstring or another text across lines (a help text, a README) is prose, like a comment.
            in_docstring = in_docstring != bool(quotes & 1)
            continue
        if not stripped or stripped.startswith(COMMENT_PREFIX[lang]):
            continue
        if definition_depth or CONSTANT_DEFINITION.search(raw):
            # A named constant's definition, to its last line (a table of values).
            if lang in PROGRAMMING:
                code = QUOTED.sub('""', raw.split(" #")[0] if lang == "python" else raw.split(" //")[0])
                opened = sum(map(code.count, OPENING)) - sum(map(code.count, CLOSING))
                definition_depth = max(0, definition_depth + opened)
            continue
        marker = " #" if lang in ("shell", "compose", "python", "dockerfile") else " //"
        code, _, comment = raw.partition(marker)
        if comment.strip():
            # A number explained by a comment on its line, used once (AGENTS.md section 5).
            continue
        if lang in ("shell", "compose", "dockerfile"):
            code = SHELL_SYNTAX.sub(" ", HYPHENATED_NAME.sub(" ", code))
        code = OCTAL_MODE.sub(" ", HTTP_STATUS.sub(" ", code))
        if lang in PROGRAMMING:
            # Strings hold no numeric literals, and an array index is a position,
            # not a policy (ESLint no-magic-numbers ignoreArrayIndexes).
            code = ARRAY_INDEX.sub("[ ]", QUOTED.sub('""', code))
        if lang == "typescript":
            code = UTILITY_CLASS.sub(" ", NAMED_VALUE.sub(" ", code))
        code = NOT_NUMBERS.sub(" ", QUOTED.sub(lambda m: NOT_NUMBERS.sub(" ", m.group(0)), code))
        for match in NUMBER.finditer(code):
            if match.group(1).replace("_", "") not in ("0", "1"):
                found.append(Finding(path, number, match.group(1), stripped[:MAX_SHOWN_CHARS]))
    return found


def scan(root: Path) -> list[Finding]:
    files = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True).stdout.split()
    allow_files, allow_lines = load_allow()
    findings = []
    for path in files:
        lang = language(path)
        if lang is None or path in allow_files:
            continue
        try:
            text = (root / path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        findings += [f for f in scan_text(path, text, lang) if (f.path, f.line) not in allow_lines]
    return findings


def main(argv: list[str]) -> int:
    command = argv[1] if argv[1:] else None
    if command not in ("report", "check"):
        print(__doc__.split("Usage:")[1].split("Exit codes:")[0].strip(), file=sys.stderr)
        return EXIT_USAGE
    try:
        findings = scan(ROOT)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"magic_numbers: {error}", file=sys.stderr)
        return EXIT_USAGE
    if argv[1] == "report" and "--by-file" in argv:
        for path, count in Counter(f.path for f in findings).most_common():
            print(f"{count:5d}  {path}")
    else:
        for f in findings:
            print(f"{f.path}:{f.line}: {f.value}: {f.text}")
    print(f"magic_numbers: {len(findings)} bare number(s)", file=sys.stderr)
    if argv[1] == "check" and findings:
        print(FIX_HINT, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
