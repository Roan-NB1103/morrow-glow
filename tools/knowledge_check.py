"""Check the project vocabulary docs/knowledge/project.ttl against the repository.

The vocabulary (S0) says where each part of morrow-glow is implemented, which
tests hold it and which decision records set it. This check keeps those claims
true, offline and with the standard library only:

  1. every path (project:implementedBy, project:documentedIn, project:path)
     exists;
  2. every reference (project:testedBy, project:decidedBy, project:dependsOn,
     project:reads, project:writes, project:provides, project:consumes) names
     a resource defined in the file, of the expected kind;
  3. every part has a label and a state of implemented, partial or planned,
     and an implemented or partial part names its code (project:implementedBy);
  4. every decision record in docs/adr/ (except the template) is listed, and
     every listed one points to its own file;
  5. every interface has a label, a state and a project:specifiedIn whose
     file exists.

With --repository it checks, instead, that the repository's documents agree
(run by agents before a PR, in CI, and on demand with
`pre-commit run --hook-stage manual project-documents`):

  6. the interfaces of the vocabulary equal the entries of the
     overview in docs/architecture/interfaces.md, both ways, and the section
     each project:specifiedIn names exists;
  7. every route of the Control Plane's openapi.json is named in
     interfaces.md;
  8. the map docs/README.md links every document of the repository (Markdown
     and Turtle files, except per-PR progress files, test fixtures and spike
     results; decision records through docs/adr/, which check 4 covers), and
     every relative link of the map and of interfaces.md resolves, sections
     included;
  9. the handbook's SUMMARY.md lists every page of the book, and every
     relative link between its pages resolves.

It reads the subset of Turtle the file uses: @prefix lines, prefixed names,
IRIs in angle brackets, plain string literals, `a`, `;`, `,` and `.`; no
blank nodes, collections or multi-line strings. Anything else is reported as
an error rather than skipped. The full RDF and SHACL check runs in the
Control Plane's tests when the pinned Open Ontologies binary is present.

Usage: python3 tools/knowledge_check.py [--repository] [FILE]   (default docs/knowledge/project.ttl)
Exit status: 0 when every check passes, 1 when a check fails, 2 when the file
cannot be read or parsed.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FILE = ROOT / "docs" / "knowledge" / "project.ttl"
ADR_DIR = ROOT / "docs" / "adr"
ADR_TEMPLATE = "0000-template.md"
# Checks 5 to 7 read the whole repository and may ask for edits in other
# files, so they run on demand and in CI, not on every commit.
REPOSITORY_FLAG = "--repository"
MAP = "docs/README.md"
INTERFACES = "docs/architecture/interfaces.md"
OPENAPI = "crates/control-plane/src/openapi.json"
# Documents the map need not link one by one: progress files (one per PR),
# recorded test fixtures and generated spike results.
UNLISTED = re.compile(r"^docs/progress/|/fixtures/|^spikes/[^/]+/results/")
# Directories the map may link as a whole, because another check lists each
# file in them (check 4 for decision records, check_handbook for the book).
LISTED_ELSEWHERE = ("docs/adr/", "docs/handbook/ja/src/", "docs/handbook/en/src/")
# The book in each language; its pictures, for both, lie beside them.
HANDBOOKS = ("docs/handbook/ja/src/", "docs/handbook/en/src/")
HANDBOOK_PICTURES = "docs/handbook/images/"
INTERFACE_ENTRY = re.compile(r"^\| \[([A-Z][A-Z0-9-]*)\]\(#")
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*$")
# Exit status when the input could not be read (as Rust's EXIT_USAGE).
EXIT_USAGE = 2

PREFIX = "project"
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
    "provides": ("Interface",),
    "consumes": ("Interface",),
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
                    problems.append(f"project:{name} {prop} {path!r}: must be a path inside the repository")
                elif not (root / path).exists():
                    problems.append(f"project:{name} {prop} {path!r}: no such file or directory")
        for prop, allowed in REFERENCES.items():
            for ref in values.get(prop, []):
                target = local(ref)
                if target is None or target not in kinds:
                    problems.append(f"project:{name} {prop} {ref}: not defined in this file")
                elif not kinds[target] & set(allowed):
                    problems.append(f"project:{name} {prop} {ref}: is a {sorted(kinds[target])[0]}, expected {' or '.join(allowed)}")
        if kinds.get(name, set()) & set(PART_KINDS):
            if not values.get("rdfs:label"):
                problems.append(f"project:{name}: has no rdfs:label")
            states = values.get("state", [])
            if len(states) != 1 or states[0] not in STATES:
                problems.append(f"project:{name}: needs exactly one state of {', '.join(STATES)}")
            elif states[0] != "planned" and not values.get("implementedBy"):
                problems.append(f"project:{name}: is {states[0]} but names no code (implementedBy)")
        if "Interface" in kinds.get(name, set()):
            if not values.get("rdfs:label"):
                problems.append(f"project:{name}: has no rdfs:label")
            states = values.get("state", [])
            if len(states) != 1 or states[0] not in STATES:
                problems.append(f"project:{name}: needs exactly one state of {', '.join(STATES)}")
            specs = values.get("specifiedIn", [])
            if len(specs) != 1:
                problems.append(f"project:{name}: needs exactly one specifiedIn (path#anchor)")
            else:
                # The file only: a renamed heading must not stop a commit;
                # the section is checked with --repository.
                problem = broken_link(root, root, specs[0].partition("#")[0])
                if problem:
                    problems.append(f"project:{name} specifiedIn {specs[0]!r}: {problem}")
        if "Decision" in kinds.get(name, set()):
            paths = values.get("path", [])
            match = ADR_FILE.match(paths[0]) if len(paths) == 1 else None
            if not match or f"ADR-{match.group(1)}" != name:
                problems.append(f"project:{name}: needs one path docs/adr/{name[4:]}-<title>.md")

    if adr_dir is not None:
        listed = {values["path"][0] for name, values in props.items()
                  if "Decision" in kinds.get(name, set()) and values.get("path")}
        for adr in sorted(adr_dir.glob("[0-9][0-9][0-9][0-9]-*.md")):
            rel = adr.relative_to(root).as_posix()
            if adr.name != ADR_TEMPLATE and rel not in listed:
                problems.append(f"{rel}: decision record not listed in the vocabulary")
    return problems


def slug(heading: str) -> str:
    """The anchor GitHub gives a Markdown heading."""
    text = heading.strip().lower().replace("`", "")
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors(file: Path) -> set[str]:
    found = set()
    for line in file.read_text(encoding="utf-8").splitlines():
        m = HEADING.match(line)
        if m:
            found.add(slug(m.group(1)))
    return found


def broken_link(root: Path, base: Path, target: str) -> str | None:
    """Why a relative link from a file in `base` does not resolve, else None."""
    if re.match(r"^[a-z]+:", target):
        return None
    path, _, anchor = target.partition("#")
    file = (base / path).resolve() if path else None
    if file is not None:
        try:
            file.relative_to(root.resolve())
        except ValueError:
            return "points outside the repository"
        if not file.exists():
            return "no such file or directory"
    if anchor:
        if file is None or file.suffix == ".md":
            if anchor not in anchors(file):
                return f"no section #{anchor}"
    return None


def links(root: Path, rel: str) -> list[tuple[str, str | None]]:
    """Each relative link of a Markdown file with why it is broken, or None."""
    file = root / rel
    found = []
    for target in LINK.findall(file.read_text(encoding="utf-8")):
        if target.startswith("#"):
            target = rel.rsplit("/", 1)[-1] + target
        found.append((target, broken_link(root, file.parent, target)))
    return found


def declared_interfaces(text: str) -> dict[str, str]:
    """Each project:Interface of the vocabulary with its specifiedIn ("" if none)."""
    _, triples = parse(text)
    names = {local(s) for s, p, (_, o) in triples if p == "a" and local(o) == "Interface" and local(s)}
    specs = {local(s): o[1:-1] for s, p, (k, o) in triples
             if local(s) in names and local(p) == "specifiedIn" and k == "string"}
    return {name: specs.get(name, "") for name in names}


def check_interfaces(root: Path, declared: dict[str, str]) -> list[str]:
    """Checks 6 and 7: the overview of interfaces.md equals the declared
    interfaces, and it names every route of openapi.json."""
    problems = []
    for name, spec in sorted(declared.items()):
        problem = broken_link(root, root, spec) if spec else None
        if problem:
            problems.append(f"project:{name} specifiedIn {spec!r}: {problem}; point it at a "
                            f"heading of {INTERFACES}")
    text = (root / INTERFACES).read_text(encoding="utf-8")
    listed = {m.group(1) for line in text.splitlines() if (m := INTERFACE_ENTRY.match(line))}
    for name in sorted(listed - set(declared)):
        problems.append(f"{INTERFACES}: {name} has no project:{name} a project:Interface; "
                        f"add it to the interfaces section of {DEFAULT_FILE.relative_to(ROOT).as_posix()}")
    for name in sorted(set(declared) - listed):
        problems.append(f"project:{name}: not in the overview of {INTERFACES}; "
                        f"add a row | [{name}](#section) | ... | or remove the resource")
    spec = root / OPENAPI
    if spec.exists():
        for route in sorted(json.loads(spec.read_text(encoding="utf-8")).get("paths", {})):
            if not re.search(re.escape(route) + r"(?![\w/{])", text):
                problems.append(f"{INTERFACES}: route {route} of {OPENAPI} is not named; "
                                f"write it in full in the API-CP route table")
    return problems


def check_map(root: Path, documents: list[str]) -> list[str]:
    """Check 8: the map links every document, and its links and those of
    interfaces.md resolve."""
    if not (root / MAP).exists():
        return [f"{MAP}: the map of documents is missing"]
    problems = []
    for rel in (MAP, INTERFACES):
        if (root / rel).exists():
            for target, problem in links(root, rel):
                if problem:
                    problems.append(f"{rel}: link {target}: {problem}; fix the link or "
                                    f"the heading it points to (anchors follow GitHub's heading ids)")
    linked = set()
    for target, problem in links(root, MAP):
        if not problem and not re.match(r"^[a-z]+:", target):
            path = target.partition("#")[0]
            full = ((root / MAP).parent / path).resolve() if path else (root / MAP).resolve()
            rel = full.relative_to(root.resolve()).as_posix()
            linked.add(rel + "/" if full.is_dir() else rel)
    for rel in documents:
        if rel == MAP or UNLISTED.search(rel):
            continue
        if rel in linked or any(rel.startswith(d) and d in linked for d in LISTED_ELSEWHERE):
            continue
        problems.append(f"{rel}: document not linked from the map {MAP}; add "
                        f"[{Path(rel).name}]({os.path.relpath(root / rel, (root / MAP).parent)}) "
                        f"to its row under 'By kind' (and to a situation that needs it)")
    return problems


def check_handbook(root: Path, documents: list[str]) -> list[str]:
    """Each language's SUMMARY.md lists every page, every link resolves, and the languages have the same pages."""
    problems, languages = [], {}
    for handbook in HANDBOOKS:
        pages = [d for d in documents if d.startswith(handbook)]
        if not pages:
            continue
        languages[handbook] = {page.removeprefix(handbook) for page in pages}
        summary = handbook + "SUMMARY.md"
        if summary not in pages:
            problems.append(f"{summary}: the handbook's table of contents is missing")
            continue
        inside = [(root / part).resolve() for part in (handbook, HANDBOOK_PICTURES)]
        for page in pages:
            for target, problem in links(root, page):
                if problem:
                    problems.append(f"{page}: link {target}: {problem}")
                elif not re.match(r"^[a-z]+:", target):
                    file = ((root / page).parent / target.partition("#")[0]).resolve()
                    if not any(file.is_relative_to(part) for part in inside):
                        problems.append(f"{page}: link {target}: outside the book, where it does not resolve; "
                                        "use the page's GitHub URL")
        listed = {handbook + target.partition("#")[0] for target, _ in links(root, summary)}
        problems += [f"{page}: not listed in {summary}" for page in pages
                     if page != summary and page not in listed]
    every = set().union(*languages.values())
    return problems + [f"{handbook}{page}: missing; another language has this page"
                       for handbook, pages in languages.items() for page in sorted(every - pages)]


def tracked_documents(root: Path) -> list[str]:
    """The repository's Markdown and Turtle files, as git tracks them."""
    out = subprocess.run(["git", "ls-files", "-z", "*.md", "*.ttl"], cwd=root,
                         capture_output=True, check=True).stdout
    return sorted(p for p in out.decode("utf-8").split("\0") if p)


def main(argv: list[str]) -> int:
    args = argv[1:]
    repository = REPOSITORY_FLAG in args
    args = [a for a in args if a != REPOSITORY_FLAG]
    file = Path(args[0]) if args else DEFAULT_FILE
    try:
        text = file.read_text(encoding="utf-8")
        if repository:
            problems = check_interfaces(ROOT, declared_interfaces(text))
            documents = tracked_documents(ROOT)
            problems += check_map(ROOT, documents)
            problems += check_handbook(ROOT, documents)
        else:
            problems = check(text, ROOT, ADR_DIR)
    except (OSError, ParseError, subprocess.CalledProcessError) as error:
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
