#!/usr/bin/env python3
"""Offline check of an npm lockfile (package-lock.json, lockfile v3), the npm
counterpart of tools/cargo-deny.sh.

  npm_lockfile.py check [LOCKFILE]   default: apps/web/package-lock.json, if present
  npm_lockfile.py selftest

Every package must come from registry.npmjs.org with a sha512 integrity hash
and carry a license on the allow list: a narrow list for packages shipped in
the web build (not "dev"), a wider one for build and test tools. A package
with an install script is refused unless listed below, and the project's
.npmrc must turn install scripts off. Adding a license or a script is a
founder decision (AGENTS.md, license watch). Exit status 0, 1 on a finding,
2 on an unusable lockfile.
"""

import json
import re
import sys
from pathlib import Path

REGISTRY = "https://registry.npmjs.org/"
# Shipped in the web build. ISC and BSD-3-Clause: founder decision 2026-12-22
# (ADR-0017; d3 under Recharts), the same obligations as MIT. The build ships
# the bundled packages' license texts (Vite build.license). 0BSD: founder
# decision 2027-01-02 (ADR-0031; tslib under DuckDB-WASM), no obligations.
RUNTIME = {"MIT", "Apache-2.0", "ISC", "BSD-3-Clause", "0BSD"}
# Packages whose package.json has the old "licenses" list, which npm does not
# copy into the lockfile: (name, version) -> the license read there. Founder
# decision 2027-01-02.
READ = {("json-bignum", "0.0.3"): "MIT"}
# Build and test tools only (never shipped, never committed). Founder decision
# 2026-12-22 (agent session): MPL-2.0 (lightningcss; file-level copyleft, not
# modified), CC-BY-4.0 (caniuse-lite's browser data), the permissive ISC,
# BSD-2/3-Clause, BlueOak-1.0.0 and 0BSD. Python-2.0 and CC0-1.0 are not on the
# list: no package needs them.
DEV = RUNTIME | {"BSD-2-Clause", "BlueOak-1.0.0", "CC-BY-4.0", "MPL-2.0"}
# Optional, macOS only; its script never runs (ignore-scripts in .npmrc).
SCRIPTS = {"fsevents"}
DEFAULT = Path("apps/web/package-lock.json")
# npm 7 and later write version 3; it holds the "packages" map that is checked.
LOCKFILE_VERSION = 3
# Exit status when the input could not be read (as Rust's EXIT_USAGE).
EXIT_USAGE = 2


def allowed(expression: str, licenses: set[str]) -> bool:
    """A license, an OR of licenses ("(MIT OR CC0-1.0)": one allowed) or an
    AND of such terms ("MIT AND ISC": every term allowed)."""
    terms = re.split(r"\s+AND\s+", expression.strip().strip("()"))
    return all(
        any(part.strip().strip("()") in licenses for part in re.split(r"\s+OR\s+", term))
        for term in terms
    )


def findings(lock: dict, npmrc: str) -> list[str]:
    out = []
    if lock.get("lockfileVersion") != LOCKFILE_VERSION:
        out.append(f"lockfileVersion must be {LOCKFILE_VERSION}")
    if not re.search(r"^ignore-scripts\s*=\s*true\s*$", npmrc, re.M):
        out.append(".npmrc must set ignore-scripts=true")
    for path, pkg in sorted(lock.get("packages", {}).items()):
        if not path or pkg.get("link"):
            continue
        name = path.rsplit("node_modules/", 1)[-1]
        # A bundled package ("inBundle") ships inside its parent's tarball,
        # whose source and sha512 hash are checked on the parent's entry.
        if not pkg.get("inBundle") and not str(pkg.get("resolved", "")).startswith(REGISTRY):
            out.append(f"{name}: not from {REGISTRY}")
        if not pkg.get("inBundle") and not str(pkg.get("integrity", "")).startswith("sha512-"):
            out.append(f"{name}: no sha512 integrity")
        licenses = DEV if pkg.get("dev") else RUNTIME
        license_ = pkg.get("license") or READ.get((name, pkg.get("version")))
        if not allowed(str(license_ or ""), licenses):
            scope = "dev" if pkg.get("dev") else "shipped"
            out.append(f"{name}: license {pkg.get('license')!r} not allowed ({scope})")
        if pkg.get("hasInstallScript") and name not in SCRIPTS:
            out.append(f"{name}: has an install script")
    return out


def check(lockfile: Path) -> int:
    try:
        lock = json.loads(lockfile.read_text())
        npmrc_path = lockfile.parent / ".npmrc"
        npmrc = npmrc_path.read_text() if npmrc_path.exists() else ""
    except (OSError, ValueError) as e:
        print(f"error: {lockfile}: {e}", file=sys.stderr)
        return EXIT_USAGE
    problems = findings(lock, npmrc)
    for problem in problems:
        print(f"FAIL  {problem}")
    packages = [p for k, p in lock.get("packages", {}).items() if k]
    shipped = sum(1 for p in packages if not p.get("dev"))
    print(f"{lockfile}: {len(packages)} packages ({shipped} shipped), {len(problems)} finding(s)")
    return 1 if problems else 0


def selftest() -> int:
    good = {"resolved": REGISTRY + "a/-/a-1.0.0.tgz", "integrity": "sha512-x", "license": "MIT"}
    lock = {"lockfileVersion": LOCKFILE_VERSION, "packages": {
        "": {"name": "web"},
        "node_modules/a": good,
        "node_modules/b": {**good, "license": "(MIT OR CC0-1.0)"},
        "node_modules/c": {**good, "license": "MPL-2.0", "dev": True},
        "node_modules/fsevents": {**good, "dev": True, "optional": True, "hasInstallScript": True},
        "node_modules/i": {**good, "license": "MIT AND Apache-2.0"},
        "node_modules/i/node_modules/j": {"license": "MIT", "inBundle": True},
        "node_modules/m": {**good, "license": "MIT AND ISC AND BSD-3-Clause"},
        "node_modules/n": {**good, "license": "0BSD"},
        "node_modules/json-bignum": {**good, "license": None, "version": "0.0.3"},
    }}
    assert findings(lock, "ignore-scripts=true\n") == [], findings(lock, "ignore-scripts=true\n")
    bad = {"lockfileVersion": LOCKFILE_VERSION, "packages": {
        "node_modules/d": {**good, "license": "MPL-2.0"},
        "node_modules/e": {**good, "license": "GPL-3.0-only", "dev": True},
        "node_modules/f": {**good, "resolved": "https://example.com/f.tgz"},
        "node_modules/g": {**good, "integrity": "sha1-x"},
        "node_modules/h": {**good, "hasInstallScript": True},
        "node_modules/k": {**good, "license": "MIT AND MPL-2.0"},
        "node_modules/k/node_modules/l": {"license": "MPL-2.0", "inBundle": True},
        "node_modules/json-bignum": {**good, "license": None, "version": "0.0.4"},
        "node_modules/o": {**good, "license": "BlueOak-1.0.0"},
    }}
    got = findings(bad, "")
    assert got[0].startswith(".npmrc"), got
    assert [g.split(":")[0] for g in got[1:]] == ["d", "e", "f", "g", "h", "json-bignum", "k", "l", "o"], got
    print("selftest ok")
    return 0


def main(argv: list[str]) -> int:
    match argv:
        case ["selftest"]:
            return selftest()
        case ["check", path]:
            return check(Path(path))
        case ["check"]:
            if not DEFAULT.exists():
                print(f"{DEFAULT}: not present, nothing to check")
                return 0
            return check(DEFAULT)
    print(__doc__, file=sys.stderr)
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
