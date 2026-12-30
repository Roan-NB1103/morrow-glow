#!/usr/bin/env python3
"""Resolve and propagate the project's own domains from config/domains.toml.

One config file holds the domains and published identifiers the project
controls (config/domains.toml). Code reads that file itself when it is built or
run (ADR-0022 decision 3). Text files, which cannot, carry the value in
`domains:begin ... domains:end` blocks: in the files listed under [managed] in
the config, this tool replaces the line between the markers by the resolved
value (optionally through a one-line `fmt` template).

A managed block looks like this (any comment syntax; the value line takes the
indentation of the begin marker):

    <!-- domains:begin env=prod key=site_domain fmt="`{}`" -->
    `www.example.org`
    <!-- domains:end -->

`key` is an environment key (then `env` is required) or a published
identifier (then `env` must be absent, because identifiers are the same in
every environment). `fmt` is optional; `{}` stands for the value.

Commands:
  check     Offline. Validate the config; fail if a managed block is out of
            sync, or if a tracked code/config file hard-codes a managed value
            outside a managed block. With meta.status = "final" it also
            refuses placeholder values. For pre-commit and CI.
  write     Render the config into the managed blocks.
  show [ENV]  Print the resolved values (all environments, or one).
  selftest  Self-contained checks of the validator, renderer and scanner.

Exit codes: 0 ok, 1 a problem (invalid config or drift), 2 could not run.
Standard library only; Python 3.11+ (tomllib).
"""

from __future__ import annotations

import argparse
import pathlib
import re
import subprocess
import sys

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    sys.exit("error: Python 3.11 or newer is required (tomllib)")

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "domains.toml"

# Published identifiers: one value for every environment, because an IRI or an
# apiVersion group that changed between environments would change identity
# (GRAND_DESIGN.md §3 "Published identifiers are permanent").
ID_KEYS = ("iri_base", "api_group")
# Per-environment keys.
ENV_KEYS = ("site_domain",)
TOP_LEVEL = {"meta", "managed", "identifiers", "environments"}
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
# A value is rendered into docs and code: allow only URL/host characters,
# so a value can never inject a second line or shell syntax.
SAFE_VALUE = re.compile(r"[A-Za-z0-9.:/_-]+")
# Reserved names (RFC 2606 / RFC 6761) that mark a value as a placeholder.
PLACEHOLDER = re.compile(
    r"(^|[./])(example|test|invalid|localhost)($|[/:])"
    r"|(^|[./])example\.(com|net|org)($|[/:])"
)
BLOCK = re.compile(
    r"(?P<begin>[^\n]*domains:begin\b[^\n]*)\n"
    r"(?P<body>.*?)"
    r"(?P<end>[^\n]*domains:end\b[^\n]*)",
    re.DOTALL,
)
# Exit status for a usage error or a run that could not start (as Rust's EXIT_USAGE).
EXIT_USAGE = 2

FMT = re.compile(r"\bfmt=(?:\"(?P<double>[^\"\n]*)\"|'(?P<single>[^'\n]*)')")
ATTR = re.compile(r"\b(env|key)=([A-Za-z0-9_]+)")
# Tracked files scanned for hard-coded copies of a managed value. Markdown is
# not scanned: ADRs and progress records cite values as history, and a doc
# that must track the current value uses a managed block (ADR-0009).
SCAN_SUFFIXES = {
    ".rs", ".py", ".ts", ".tsx", ".js", ".mjs", ".json", ".toml", ".yaml", ".yml",
    ".sh", ".sql", ".html", ".env", ".ttl", ".rdf", ".owl", ".jsonld", ".nt", ".nq",
}
SCAN_NAMES = {"Dockerfile", "Containerfile", "Makefile", "justfile"}


class ConfigError(Exception):
    pass


def is_placeholder(value: str) -> bool:
    return not value or value in LOOPBACK or bool(PLACEHOLDER.search(value))


def needle(value: str) -> str:
    """The text a hard-coded copy would contain: the value without scheme."""
    return re.sub(r"^[a-z][a-z0-9+.-]*://", "", value).rstrip("/")


def _check_keys(where: str, table: object, keys: tuple[str, ...]) -> dict:
    if not isinstance(table, dict):
        raise ConfigError(f"{where} must be a table")
    missing = [k for k in keys if k not in table]
    unknown = sorted(set(table) - set(keys))
    if missing:
        raise ConfigError(f"{where} is missing keys: {', '.join(missing)}")
    if unknown:
        raise ConfigError(f"{where} has unknown keys: {', '.join(unknown)}")
    for key in keys:
        value = table[key]
        if not isinstance(value, str) or not SAFE_VALUE.fullmatch(value):
            raise ConfigError(f"{where}.{key} must be a non-empty host or URL (characters A-Z a-z 0-9 . : / _ -)")
    return dict(table)


def validate(data: dict) -> dict:
    unknown = sorted(set(data) - TOP_LEVEL)
    if unknown:
        raise ConfigError(f"unknown top-level tables: {', '.join(unknown)}")
    meta = data.get("meta", {})
    status = meta.get("status")
    if status not in ("placeholder", "final"):
        raise ConfigError('meta.status must be "placeholder" or "final"')
    order = meta.get("environments")
    if not isinstance(order, list) or not order or any(not isinstance(e, str) for e in order):
        raise ConfigError("meta.environments must be a non-empty list of names")
    if len(set(order)) != len(order):
        raise ConfigError("meta.environments lists an environment twice")

    ids = _check_keys("identifiers", data.get("identifiers", {}), ID_KEYS)
    table = data.get("environments", {})
    extra = sorted(set(table) - set(order))
    if extra:
        raise ConfigError(f"environments defined but not listed in meta.environments: {', '.join(extra)}")
    env = {}
    for name in order:
        if name not in table:
            raise ConfigError(f"environment {name!r} is listed but not defined")
        env[name] = _check_keys(f"environments.{name}", table[name], ENV_KEYS)

    # Loopback rules (D007): dev is reached on loopback only; every other
    # environment is reached on a real name, never on loopback.
    for name, values in env.items():
        local = values["site_domain"] in LOOPBACK
        if name == "dev" and not local:
            raise ConfigError("environments.dev.site_domain must be a loopback name (D007)")
        if name != "dev" and local:
            raise ConfigError(f"environments.{name}.site_domain must not be a loopback name")

    managed = data.get("managed", {}).get("files", [])
    if not isinstance(managed, list) or any(not isinstance(f, str) for f in managed):
        raise ConfigError("managed.files must be a list of paths")

    if status == "final":
        bad = [f"identifiers.{k}" for k in ID_KEYS if is_placeholder(ids[k])]
        bad += [f"environments.{n}.site_domain" for n in order if n != "dev" and is_placeholder(env[n]["site_domain"])]
        if bad:
            raise ConfigError('meta.status is "final" but these are still placeholders: ' + ", ".join(bad))
    return {"status": status, "order": order, "ids": ids, "env": env, "managed": managed}


def load() -> dict:
    if not CONFIG.exists():
        raise ConfigError(f"{CONFIG.relative_to(ROOT)} not found")
    try:
        with CONFIG.open("rb") as handle:
            data = tomllib.load(handle)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{CONFIG.relative_to(ROOT)} is not valid TOML: {error}") from error
    return validate(data)


def block_value(cfg: dict, begin: str) -> str:
    fmt_match = FMT.search(begin)
    fmt = None
    if fmt_match:
        fmt = fmt_match["double"] if fmt_match["double"] is not None else fmt_match["single"]
        begin = begin[: fmt_match.start()] + begin[fmt_match.end():]
        if "{}" not in fmt:
            raise ConfigError("a domains:begin fmt template must contain {}")
    attrs = dict(ATTR.findall(begin))
    key, env = attrs.get("key"), attrs.get("env")
    if key in ID_KEYS:
        if env is not None:
            raise ConfigError(f"{key} is the same in every environment; drop env= from its domains:begin marker")
        value = cfg["ids"][key]
    elif key in ENV_KEYS:
        if env is None:
            raise ConfigError(f"a domains:begin marker for {key} needs env=")
        if env not in cfg["env"]:
            raise ConfigError(f"a domains:begin marker refers to unknown environment {env!r}")
        value = cfg["env"][env][key]
    else:
        raise ConfigError(f"a domains:begin marker refers to unknown key {key!r}")
    return fmt.replace("{}", value) if fmt else value


def render_blocks(cfg: dict, text: str) -> str:
    if text.count("domains:begin") != len(BLOCK.findall(text)) or text.count("domains:end") != text.count("domains:begin"):
        raise ConfigError("unbalanced domains:begin / domains:end markers")

    def repl(match: re.Match) -> str:
        if "domains:begin" in match.group("body"):
            raise ConfigError("a domains:begin marker is not closed before the next one")
        begin = match.group("begin")
        indent = begin[: len(begin) - len(begin.lstrip())]
        return f"{begin}\n{indent}{block_value(cfg, begin)}\n{match.group('end')}"

    return BLOCK.sub(repl, text)


def strip_blocks(text: str) -> str:
    """Text outside managed blocks (the markers stay, the values go)."""
    return BLOCK.sub(lambda m: f"{m.group('begin')}\n{m.group('end')}", text)


def managed_files(cfg: dict) -> list[pathlib.Path]:
    files = []
    for rel in cfg["managed"]:
        path = ROOT / rel
        if not path.is_file():
            raise ConfigError(f"managed.files lists {rel}, which does not exist")
        if "domains:begin" not in path.read_text(encoding="utf-8"):
            raise ConfigError(f"managed.files lists {rel}, but it has no domains:begin block")
        files.append(path)
    return files


def scan_needles(cfg: dict) -> set[str]:
    """Managed values that code and config must not hard-code (dev's loopback
    names are ordinary words in code and are not scanned)."""
    values = list(cfg["ids"].values())
    values += [cfg["env"][n]["site_domain"] for n in cfg["order"] if n != "dev"]
    return {needle(v) for v in values if needle(v)}


def hardcoded(needles: set[str], files: list[tuple[str, str]]) -> list[tuple[str, str]]:
    hits = []
    for rel, text in files:
        hit = next((n for n in sorted(needles, key=len, reverse=True) if n in text), None)
        if hit:
            hits.append((rel, hit))
    return hits


def tracked_files() -> list[str]:
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files", "--cached", "-z"],
            check=True, capture_output=True,
        ).stdout.decode("utf-8")
        return [p for p in out.split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        skip = {".git", "target", "node_modules", ".venv"}
        return [
            str(p.relative_to(ROOT)) for p in ROOT.rglob("*")
            if p.is_file() and not skip.intersection(p.relative_to(ROOT).parts)
        ]


def scan_inputs(cfg: dict) -> list[tuple[str, str]]:
    managed = {str(p.relative_to(ROOT)) for p in managed_files(cfg)}
    inputs = []
    for rel in tracked_files():
        path = ROOT / rel
        if rel == "config/domains.toml":
            continue
        if path.suffix.lower() not in SCAN_SUFFIXES and path.name not in SCAN_NAMES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        inputs.append((rel, strip_blocks(text) if rel in managed else text))
    return inputs


def cmd_write(cfg: dict) -> int:
    for path in managed_files(cfg):
        text = path.read_text(encoding="utf-8")
        new = render_blocks(cfg, text)
        if new != text:
            path.write_text(new, encoding="utf-8")
            print(f"updated managed block(s) in {path.relative_to(ROOT)}")
    print("done; run `python3 tools/domains.py check` to verify")
    return 0


def cmd_check(cfg: dict) -> int:
    problems = 0

    def fail(msg: str) -> None:
        nonlocal problems
        problems += 1
        print(f"FAIL  {msg}")

    for path in managed_files(cfg):
        rel = path.relative_to(ROOT)
        text = path.read_text(encoding="utf-8")
        if render_blocks(cfg, text) != text:
            fail(f"{rel} has a managed block out of sync; run `python3 tools/domains.py write`")
        else:
            print(f"ok    {rel} managed block(s) in sync")

    inputs = scan_inputs(cfg)
    hits = hardcoded(scan_needles(cfg), inputs)
    for rel, hit in hits:
        fail(f"{rel} hard-codes {hit!r}; read it from config/domains.toml or use a managed block")
    if not hits:
        print(f"ok    no hard-coded managed value in {len(inputs)} tracked code/config files")

    print(f"\nstatus={cfg['status']}; " + "; ".join(f"{e}={cfg['env'][e]['site_domain']}" for e in cfg["order"]))
    print(f"{problems} problem(s)")
    return 1 if problems else 0


def cmd_show(cfg: dict, env: str | None) -> int:
    if env and env not in cfg["env"]:
        print(f"FAIL  unknown environment {env!r}; known: {', '.join(cfg['order'])}")
        return 1
    print(f"status = {cfg['status']}")
    print("[identifiers]")
    for key, value in cfg["ids"].items():
        print(f"  {key} = {value}")
    for name in cfg["order"]:
        if env and name != env:
            continue
        print(f"[{name}]")
        for key, value in cfg["env"][name].items():
            print(f"  {key} = {value}")
    return 0


def cmd_selftest() -> int:
    failures = 0

    def expect(name: str, ok: bool) -> None:
        nonlocal failures
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
        failures += 0 if ok else 1

    def rejects(name: str, fn) -> None:
        try:
            fn()
        except ConfigError:
            expect(name, True)
        else:
            expect(name, False)

    def config(status: str = "placeholder", dev: str = "localhost", prod: str = "x.example",
               iri: str = "https://x.example", group: str = "semantic.x.example") -> dict:
        return {
            "meta": {"status": status, "environments": ["dev", "prod"]},
            "managed": {"files": []},
            "identifiers": {"iri_base": iri, "api_group": group},
            "environments": {"dev": {"site_domain": dev}, "prod": {"site_domain": prod}},
        }

    cfg = validate(config())
    expect("a placeholder config validates", cfg["status"] == "placeholder")
    rejects("dev must be loopback (D007)", lambda: validate(config(dev="x.example")))
    rejects("prod must not be loopback", lambda: validate(config(prod="127.0.0.1")))
    rejects("final status refuses placeholders", lambda: validate(config(status="final")))
    final = validate(config(status="final", prod="mg.dev", iri="https://w3id.org/mg/", group="semantic.mg.dev"))
    expect("final status accepts real values", final["status"] == "final")
    rejects("a value cannot inject a new line", lambda: validate(config(prod="x.example\nMG_X=1")))
    unknown = config()
    unknown["environments"]["prod"]["site_domian"] = "typo.example"
    rejects("an unknown (misspelt) key is refused", lambda: validate(unknown))

    text = "a\n  <!-- domains:begin env=prod key=site_domain fmt=\"`{}`\" -->\nSTALE\n  <!-- domains:end -->\nb\n"
    rendered = render_blocks(cfg, text)
    expect("a block is replaced, indented and formatted", "\n  `x.example`\n" in rendered and "STALE" not in rendered)
    expect("a second render is a no-op (idempotent)", render_blocks(cfg, rendered) == rendered)
    ttl = "# domains:begin key=iri_base fmt='@prefix mg: <{}/ns#> .'\nold\n# domains:end\n"
    expect("an identifier block renders without env=", "@prefix mg: <https://x.example/ns#> ." in render_blocks(cfg, ttl))
    rejects("an identifier block refuses env=", lambda: render_blocks(cfg, ttl.replace("key=", "env=prod key=")))
    rejects("an unknown key is refused", lambda: render_blocks(cfg, "<!-- domains:begin env=prod key=nope -->\nx\n<!-- domains:end -->\n"))
    rejects("an unclosed block is refused", lambda: render_blocks(cfg, "<!-- domains:begin env=prod key=site_domain -->\nx\n"))

    needles = scan_needles(cfg)
    files = [
        ("src/a.rs", 'const G: &str = "semantic.x.example";'),
        ("src/b.py", "HOST = 'localhost'"),
        ("ont/c.ttl", strip_blocks(render_blocks(cfg, ttl))),
    ]
    expect("the scan flags a hard-coded value, not dev's loopback name, not a managed block",
           [rel for rel, _ in hardcoded(needles, files)] == ["src/a.rs"])

    print(f"\n{failures} failure(s)")
    return 1 if failures else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    sub.add_parser("write")
    show = sub.add_parser("show")
    show.add_argument("env", nargs="?")
    sub.add_parser("selftest")
    args = parser.parse_args(argv)

    if args.command == "selftest":
        return cmd_selftest()
    try:
        cfg = load()
        if args.command == "check":
            return cmd_check(cfg)
        if args.command == "write":
            return cmd_write(cfg)
        if args.command == "show":
            return cmd_show(cfg, args.env)
    except ConfigError as error:
        print(f"FAIL  {error}")
        return 1
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
