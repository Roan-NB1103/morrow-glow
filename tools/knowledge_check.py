"""Check the project vocabulary docs/knowledge/project.ttl against the repository.

The vocabulary (S0) says where each part of morrow-glow is implemented, which
tests hold it and which decision records set it. This check keeps those claims
true, offline and with the standard library only:

  1. every path (p:implementedBy, p:documentedIn, p:path) exists;
  2. every reference (p:testedBy, p:decidedBy, p:dependsOn, p:reads, p:writes)
     names a resource defined in the file, of the expected kind;
  3. every part has a label and a state of implemented, partial or planned,
     and an implemented or partial part names its code (p:implementedBy);
  4. every decision record in docs/adr/ (except the template) is listed, and
     every listed one points to its own file.

It reads the subset of Turtle the file uses: @prefix lines, prefixed names,
IRIs in angle brackets, plain string literals, `a`, `;`, `,` and `.`; no
blank nodes, collections or multi-line strings. Anything else is reported as
an error rather than skipped. The full RDF and SHACL check runs in the
Control Plane's tests when the pinned Open Ontologies binary is present.

Usage: python3 tools/knowledge_check.py [FILE]   (default docs/knowledge/project.ttl)
Exit status: 0 when every check passes, 1 when a check fails, 2 when the file
cannot be read or parsed.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FILE = ROOT / "docs" / "knowledge" / "project.ttl"
ADR_DIR = ROOT / "docs" / "adr"
ADR_TEMPLATE = "0000-template.md"
# Exit status when the input could not be read (as Rust's EXIT_USAGE).
EXIT_USAGE = 2

PREFIX = "p"
STATES = ("implemented", "partial", "planned")
PATH_PROPERTIES = ("implementedBy", "documentedIn", "path")
# Reference property -> the kinds of resource it may point to.
PART_KINDS = ("Part", "Service", "Job", "Library", "Command", "Screen", "PipelineStage", "DataLayer")
REFERENCES = {
    "testedBy": ("Test",),
    "decidedBy": ("Decision",),
    "dependsOn": PART_KINDS,
    "reads": ("DataLayer",),
    "writes": ("DataLayer",),
}
ADR_FILE = re.compile(r"^docs/adr/(\d{4})-[a-z0-9-]+\.md$")

TOKEN = re.compile(
    r"""\s*(?:
      (?P<comment>\#[^\n]*)
    | (?P<iri><[^>\s]*>)
    | (?P<string>"(?:[^"\\\n]|\\.)*")
    | (?P<directive>@prefix)
    | (?P<punct>[;,.])
    | (?P<name>[A-Za-z][\w-]*:[\w-]*|:[\w-]+|a(?=\s))
    )""",
    re.VERBOSE,
)


class ParseError(Exception):
    pass


def tokens(text: str) -> list[tuple[str, str]]:
    """Split the text into (kind, value) tokens; comments are dropped."""
    out, pos = [], 0
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        match = TOKEN.match(text, pos)
        if not match:
            line = text.count("\n", 0, pos) + 1
            raise ParseError(f"line {line}: unsupported syntax near {text[pos:pos + 30].strip()!r}")
        pos = match.end()
        kind = match.lastgroup
        if kind != "comment":
            out.append((kind, match.group(kind)))
    return out


def parse(text: str) -> tuple[dict[str, str], list[tuple[str, str, tuple[str, str]]]]:
    """Return the prefixes and the triples (subject, predicate, (kind, object))."""
    toks = tokens(text)
    prefixes: dict[str, str] = {}
    triples: list[tuple[str, str, tuple[str, str]]] = []
    i = 0

    def take() -> tuple[str, str]:
        nonlocal i
        if i >= len(toks):
            raise ParseError("unexpected end of file")
        i += 1
        return toks[i - 1]

    while i < len(toks):
        kind, value = take()
        if kind == "directive":
            name, iri, dot = take(), take(), take()
            if name[0] != "name" or not name[1].endswith(":") or iri[0] != "iri" or dot != ("punct", "."):
                raise ParseError(f"malformed @prefix near {name[1]!r}")
            prefixes[name[1][:-1]] = iri[1][1:-1]
            continue
        if kind not in ("name", "iri"):
            raise ParseError(f"a subject was expected, found {value!r}")
        subject = value
        while True:
            pkind, predicate = take()
            if pkind != "name":
                raise ParseError(f"{subject}: a predicate was expected, found {predicate!r}")
            while True:
                okind, obj = take()
                if okind not in ("name", "iri", "string"):
                    raise ParseError(f"{subject} {predicate}: an object was expected, found {obj!r}")
                triples.append((subject, predicate, (okind, obj)))
                sep = take()
                if sep != ("punct", ","):
                    break
            if sep == ("punct", ";"):
                continue
            if sep == ("punct", "."):
                break
            raise ParseError(f"{subject}: ';', ',' or '.' was expected, found {sep[1]!r}")
    return prefixes, triples


def local(name: str) -> str | None:
    """The local part of a name in the project prefix, else None."""
    head, _, tail = name.partition(":")
    return tail if head == PREFIX and tail else None


def check(text: str, root: Path, adr_dir: Path | None) -> list[str]:
    """Every problem found, as one line each; empty when all checks pass."""
    prefixes, triples = parse(text)
    problems: list[str] = []
    if PREFIX not in prefixes:
        return [f"the prefix '{PREFIX}:' is not declared"]

    kinds: dict[str, set[str]] = {}
    props: dict[str, dict[str, list[str]]] = {}
    for subject, predicate, (okind, obj) in triples:
        name = local(subject)
        if name is None:
            continue
        values = props.setdefault(name, {})
        if predicate == "a":
            kind = local(obj)
            if kind:
                kinds.setdefault(name, set()).add(kind)
            continue
        key = local(predicate) or predicate
        values.setdefault(key, []).append(obj[1:-1] if okind == "string" else obj)

    for name, values in sorted(props.items()):
        for prop in PATH_PROPERTIES:
            for path in values.get(prop, []):
                if path.startswith("/") or ".." in Path(path).parts:
                    problems.append(f"p:{name} {prop} {path!r}: must be a path inside the repository")
                elif not (root / path).exists():
                    problems.append(f"p:{name} {prop} {path!r}: no such file or directory")
        for prop, allowed in REFERENCES.items():
            for ref in values.get(prop, []):
                target = local(ref)
                if target is None or target not in kinds:
                    problems.append(f"p:{name} {prop} {ref}: not defined in this file")
                elif not kinds[target] & set(allowed):
                    problems.append(f"p:{name} {prop} {ref}: is a {sorted(kinds[target])[0]}, expected {' or '.join(allowed)}")
        if kinds.get(name, set()) & set(PART_KINDS):
            if not values.get("rdfs:label"):
                problems.append(f"p:{name}: has no rdfs:label")
            states = values.get("state", [])
            if len(states) != 1 or states[0] not in STATES:
                problems.append(f"p:{name}: needs exactly one state of {', '.join(STATES)}")
            elif states[0] != "planned" and not values.get("implementedBy"):
                problems.append(f"p:{name}: is {states[0]} but names no code (implementedBy)")
        if "Decision" in kinds.get(name, set()):
            paths = values.get("path", [])
            match = ADR_FILE.match(paths[0]) if len(paths) == 1 else None
            if not match or f"ADR-{match.group(1)}" != name:
                problems.append(f"p:{name}: needs one path docs/adr/{name[4:]}-<title>.md")

    if adr_dir is not None:
        listed = {values["path"][0] for name, values in props.items()
                  if "Decision" in kinds.get(name, set()) and values.get("path")}
        for adr in sorted(adr_dir.glob("[0-9][0-9][0-9][0-9]-*.md")):
            rel = adr.relative_to(root).as_posix()
            if adr.name != ADR_TEMPLATE and rel not in listed:
                problems.append(f"{rel}: decision record not listed in the vocabulary")
    return problems


def main(argv: list[str]) -> int:
    file = Path(argv[1]) if len(argv) > 1 else DEFAULT_FILE
    try:
        text = file.read_text(encoding="utf-8")
        problems = check(text, ROOT, ADR_DIR)
    except (OSError, ParseError) as error:
        print(f"knowledge_check: {file}: {error}", file=sys.stderr)
        return EXIT_USAGE
    for line in problems:
        print(f"knowledge_check: {line}", file=sys.stderr)
    if problems:
        print(f"knowledge_check: {len(problems)} problem(s) in {file}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
