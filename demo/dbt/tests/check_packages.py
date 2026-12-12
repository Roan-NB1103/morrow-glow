"""Check that the dbt project fetches no package: only vendored local packages.

dbt-oss 2.0.15 installs the packages listed in packages.yml by itself before
other commands, not only on `dbt deps` (measured with `parse`, `compile` and
`build` on 2026-12-12, README.md "Packages"): a package from dbt's package
hub is downloaded at run time, and git and tarball packages name a URL. So the
project may list only local packages that are vendored under vendor/ (copied
into the repository with their license, recorded in the dependency
inventory), which dbt installs without network.

  check_packages.py check [--project DIR]
      Check the project (default: demo/dbt). Prints TAP-style lines; exits 1 if
      a check fails.
  check_packages.py selftest
      Check the rules on temporary projects: allowed and refused cases.

Rules:
  - no dependencies.yml (dbt also reads package entries from it);
  - no `packages:` key in dbt_project.yml;
  - packages.yml, if present, has the line `packages:` and only entries of the
    form `- local: vendor/<name>` (comments and blank lines allowed);
  - each listed package is a directory with a dbt_project.yml and a license
    file, and each directory under vendor/ is listed.
Standard library only: the allowed lines are matched exactly instead of parsing
YAML, so anything else (hub, git, tarball, private packages, versions, YAML
anchors) is refused.
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

DEFAULT_PROJECT = Path(__file__).resolve().parent.parent
ENTRY = re.compile(r"\s*-\s+local:\s+vendor/([A-Za-z0-9_]+)/?\s*")


def problems(project: Path) -> tuple[list[str], list[str]]:
    """The vendored packages found, and the rule violations."""
    found: list[str] = []
    errors: list[str] = []
    if (project / "dependencies.yml").exists():
        errors.append("dependencies.yml is not allowed: list vendored packages in packages.yml")
    if any(re.match(r"packages\s*:", line) for line in (project / "dbt_project.yml").read_text(encoding="utf-8").splitlines()):
        errors.append("dbt_project.yml must not declare packages")
    packages = project / "packages.yml"
    if packages.exists():
        seen_key = False
        for number, raw in enumerate(packages.read_text(encoding="utf-8").splitlines(), start=1):
            line = raw.split("#", 1)[0].rstrip()
            if not line.strip():
                continue
            if re.fullmatch(r"packages:\s*", line) and not seen_key:
                seen_key = True
                continue
            match = ENTRY.fullmatch(line)
            if match and seen_key:
                found.append(match.group(1))
            else:
                errors.append(f"packages.yml line {number}: only `- local: vendor/<name>` entries are allowed: {raw.strip()}")
        if not seen_key:
            errors.append("packages.yml has no `packages:` line")
    for name in found:
        directory = project / "vendor" / name
        if not (directory / "dbt_project.yml").is_file():
            errors.append(f"vendor/{name} is listed but has no dbt_project.yml")
        if not any(directory.glob("LICENSE*")) and not any(directory.glob("COPYING*")):
            errors.append(f"vendor/{name} has no license file")
    vendor = project / "vendor"
    if vendor.is_dir():
        for directory in sorted(p for p in vendor.iterdir() if p.is_dir()):
            if directory.name not in found:
                errors.append(f"vendor/{directory.name} is not listed in packages.yml")
    if len(set(found)) != len(found):
        errors.append("packages.yml lists a package twice")
    return found, errors


def check(project: Path) -> int:
    found, errors = problems(project)
    if errors:
        print("not ok - dbt packages: only vendored local packages, nothing fetched")
        for error in errors:
            print(f"#   {error}")
        return 1
    listed = ", ".join(f"vendor/{name}" for name in found) if found else "none"
    print(f"ok - dbt packages: only vendored local packages, nothing fetched (vendored: {listed})")
    return 0


def selftest() -> int:
    cases: list[tuple[str, dict[str, str], bool]] = [
        ("no packages", {}, True),
        (
            "one vendored package",
            {
                "packages.yml": "packages:\n  - local: vendor/pkg  # pinned copy\n",
                "vendor/pkg/dbt_project.yml": "name: pkg\n",
                "vendor/pkg/LICENSE": "x\n",
            },
            True,
        ),
        ("hub package", {"packages.yml": "packages:\n  - package: dbt-labs/dbt_utils\n    version: 1.3.0\n"}, False),
        ("git package", {"packages.yml": "packages:\n  - git: https://example.com/pkg.git\n    revision: v1\n"}, False),
        ("tarball package", {"packages.yml": "packages:\n  - tarball: https://example.com/pkg.tgz\n    name: pkg\n"}, False),
        ("private package", {"packages.yml": "packages:\n  - private: example/pkg\n"}, False),
        ("dependencies.yml", {"dependencies.yml": "packages:\n  - local: vendor/pkg\n"}, False),
        ("packages in dbt_project.yml", {"dbt_project.yml": "name: p\npackages:\n  - package: a/b\n"}, False),
        ("local package outside vendor/", {"packages.yml": "packages:\n  - local: ../elsewhere\n"}, False),
        ("listed package missing", {"packages.yml": "packages:\n  - local: vendor/pkg\n"}, False),
        (
            "vendored package without license",
            {"packages.yml": "packages:\n  - local: vendor/pkg\n", "vendor/pkg/dbt_project.yml": "name: pkg\n"},
            False,
        ),
        ("vendored package not listed", {"vendor/pkg/dbt_project.yml": "name: pkg\n", "vendor/pkg/LICENSE": "x\n"}, False),
        ("flow-style list", {"packages.yml": "packages: [{local: vendor/pkg}]\n"}, False),
    ]
    failures = 0
    for name, files, allowed in cases:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "dbt_project.yml").write_text("name: p\n", encoding="utf-8")
            for path, text in files.items():
                (project / path).parent.mkdir(parents=True, exist_ok=True)
                (project / path).write_text(text, encoding="utf-8")
            _, errors = problems(project)
        if (not errors) == allowed:
            print(f"ok - {name}: {'allowed' if allowed else 'refused'}")
        else:
            failures += 1
            print(f"not ok - {name}: expected {'allowed' if allowed else 'refused'}, got {errors or 'allowed'}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("check")
    p.add_argument("--project", default=str(DEFAULT_PROJECT))
    sub.add_parser("selftest")
    args = parser.parse_args()
    if args.command == "selftest":
        return selftest()
    return check(Path(args.project))


if __name__ == "__main__":
    sys.exit(main())
