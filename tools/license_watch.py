#!/usr/bin/env python3
"""Check docs/dependencies/inventory.toml (dependency and license inventory).

Default (offline, no network):
  * every entry has the required fields with allowed values;
  * every Core concern of the GRAND_DESIGN.md §2 component matrix is covered;
  * every pin found in the repository (image digests in YAML files, hashed CI
    requirements, the Rust toolchain) is listed, and every listed pin appears
    in the files the entry names;
  * every image reference in a YAML file is pinned by digest.

--online (license watch): fetch the license that PyPI, crates.io, npm or an
image label reports for each recorded version and compare it with the
recorded license. A difference fails the check: the upgrade or pin waits for
the founder's review (AGENTS.md escalation trigger). A different license on
the upstream's latest release is reported as a warning.

Exit codes: 0 ok, 1 inventory problem or license change, 2 could not check.
Standard library only; Python 3.11+.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    sys.exit("error: Python 3.11 or newer is required (tomllib)")

ROOT = pathlib.Path(__file__).resolve().parent.parent
INVENTORY = ROOT / "docs" / "dependencies" / "inventory.toml"
DESIGN = ROOT / "GRAND_DESIGN.md"

REQUIRED = ("name", "concern", "tier", "kind", "status", "version", "license",
            "license_checked", "license_source", "redistribution")
ALLOWED = {
    "tier": {"Core", "Optional", "Later", "Tooling"},
    "kind": {"container-image", "python-package", "rust-crate", "npm-package",
             "toolchain", "source", "project", "data"},
    "status": {"pinned", "proposed", "candidate", "project"},
    "redistribution": {"reference-only", "not-distributed", "statically-linked",
                       "bundled", "project", "undecided"},
}
WATCH_KEYS = {
    "pypi": ("package",),
    "crates": ("crate",),
    "npm": ("package",),
    "oci-label": ("ref", "label"),
    "manual": ("url",),
}
SPDX_EXPR = re.compile(r"^[A-Za-z0-9.+-]+( (AND|OR|WITH) [A-Za-z0-9.+-]+)*$")
DIGEST = re.compile(r"@(sha256:[0-9a-f]{64})")
# A Compose/Kubernetes image reference; every one must carry a digest.
FROM_LINE = re.compile(r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)", re.M | re.I)
# Images the project builds itself (deployments/compose/scripts/images.sh):
# morrow-glow:local and morrow-glow-<role>:local, never pulled.
LOCAL_IMAGE = re.compile(r"morrow-glow[-:]")
IMAGE_LINE = re.compile(r"^\s*-?\s*image:\s*['\"]?([^\s'\"#]+)", re.M)
EXACT_VERSION = re.compile(r"^\d+(\.\d+)*$")
MANUAL_MAX_AGE_DAYS = 180
# One registry request; PyPI, crates.io and npm answer in well under a second.
FETCH_TIMEOUT_SECONDS = 30
# A free-text license field longer than this is a license text, not a name.
MAX_LICENSE_NAME_CHARS = 60
# Exit status for a usage error or a run that could not start (as Rust's EXIT_USAGE).
EXIT_USAGE = 2

# Non-SPDX spellings seen in registry metadata, mapped to SPDX identifiers.
ALIASES = {
    "apache-2": "Apache-2.0",
    "apache 2.0": "Apache-2.0",
    "apache-2.0": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "apache license, version 2.0": "Apache-2.0",
    "apache software license": "Apache-2.0",
    "mit": "MIT",
    "mit license": "MIT",
    "mit/apache-2.0": "MIT OR Apache-2.0",
    "apache-2.0/mit": "Apache-2.0 OR MIT",
}


def normalize(value: str | None) -> str:
    """Return a comparable form of a license string."""
    if not value:
        return ""
    text = " ".join(value.split())
    return ALIASES.get(text.lower(), text).lower()


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.unchecked: list[str] = []

    def error(self, msg: str) -> None:
        self.errors.append(msg)
        print(f"FAIL  {msg}")

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)
        print(f"WARN  {msg}")

    def ok(self, msg: str) -> None:
        print(f"ok    {msg}")


# --- offline checks ---------------------------------------------------------------------------

def check_schema(components: list[dict], report: Report) -> None:
    names = set()
    today = dt.date.today()
    for c in components:
        label = c.get("name", "<unnamed>")
        for key in REQUIRED:
            if key not in c or c[key] in ("", None):
                report.error(f"{label}: missing '{key}'")
        for key, allowed in ALLOWED.items():
            if key in c and c[key] not in allowed:
                report.error(f"{label}: {key} '{c[key]}' not in {sorted(allowed)}")
        if label in names:
            report.error(f"{label}: duplicate name")
        names.add(label)
        if "license" in c and not SPDX_EXPR.match(str(c["license"])):
            report.error(f"{label}: license '{c['license']}' is not an SPDX expression")
        if not c.get("upstream_license", True):
            report.error(f"{label}: 'upstream_license' is empty")
        checked = c.get("license_checked")
        if checked is not None and (not isinstance(checked, dt.date) or checked > today):
            report.error(f"{label}: license_checked must be a past date")
        if c.get("status") in ("pinned", "proposed"):
            if not c.get("pin") or not c.get("pinned_in"):
                report.error(f"{label}: status {c['status']} needs 'pin' and 'pinned_in'")
        watch = c.get("watch")
        if c.get("kind") in ("project", "data"):
            continue
        if not isinstance(watch, dict):
            report.error(f"{label}: missing 'watch' (how the license is re-checked)")
            continue
        method = watch.get("method")
        if method not in WATCH_KEYS:
            report.error(f"{label}: watch.method '{method}' not in {sorted(WATCH_KEYS)}")
            continue
        for key in WATCH_KEYS[method]:
            if not watch.get(key):
                report.error(f"{label}: watch.{key} required for method {method}")


def core_concerns() -> list[str]:
    """Concerns marked Core in the component matrix of GRAND_DESIGN.md §2."""
    text = DESIGN.read_text(encoding="utf-8")
    start = text.index("| Concern | Default | Tier |")
    end = text.index("**Upstream validation gate:**", start)
    concerns = []
    header, _rule, *rows = text[start:end].splitlines()
    tier = [cell.strip() for cell in header.strip().strip("|").split("|")].index("Tier")
    for line in rows:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) > tier and "Core" in cells[tier]:
            concerns.append(cells[0])
    return concerns


def check_coverage(components: list[dict], report: Report) -> None:
    listed = {c.get("concern") for c in components}
    concerns = core_concerns()
    missing = [c for c in concerns if c not in listed]
    for concern in missing:
        report.error(f"Core concern '{concern}' (GRAND_DESIGN.md §2) has no inventory entry")
    if not missing:
        report.ok(f"all {len(concerns)} Core concerns of GRAND_DESIGN.md §2 are covered")


def tracked_files() -> list[pathlib.Path]:
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True,
                             capture_output=True).stdout.decode()
        return [ROOT / p for p in out.split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        return [p for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.parts]


def check_pins(components: list[dict], report: Report) -> None:
    pins = {str(c.get("pin")) for c in components if c.get("pin")}
    by_pin = {str(c["pin"]): c for c in components if c.get("pin")}

    # Repository -> inventory.
    found = 0
    for path in tracked_files():
        rel = path.relative_to(ROOT).as_posix()
        if not path.is_file():
            continue
        if path.suffix in (".yml", ".yaml"):
            text = path.read_text(encoding="utf-8", errors="replace")
            for ref in IMAGE_LINE.findall(text):
                # The project's own images are built locally from a Dockerfile,
                # whose base images are checked below; they are never pulled.
                if LOCAL_IMAGE.match(ref):
                    continue
                if not DIGEST.search(ref):
                    report.error(f"{rel}: image '{ref}' is not pinned by digest")
            for digest in DIGEST.findall(text):
                found += 1
                if digest not in pins:
                    report.error(f"{rel}: image digest {digest[:19]}… is not in the inventory")
        elif path.name == "Dockerfile" or path.name.startswith("Dockerfile."):
            if path.name.endswith(".dockerignore"):
                continue
            for ref in FROM_LINE.findall(path.read_text(encoding="utf-8", errors="replace")):
                if re.fullmatch(r"[a-z0-9_-]+", ref):
                    continue  # an earlier stage of the same file
                if LOCAL_IMAGE.match(ref):
                    continue  # the project's own local image, whose Dockerfile is checked too
                digest = DIGEST.search(ref)
                if not digest:
                    report.error(f"{rel}: base image '{ref}' is not pinned by digest")
                    continue
                found += 1
                if digest.group(1) not in pins:
                    report.error(f"{rel}: base image digest {digest.group(1)[:19]}… is not in the inventory")
        elif rel == ".github/requirements-ci.txt":
            for name, version in re.findall(r"^([A-Za-z0-9_.-]+)==([^\s\\]+)", path.read_text(), re.M):
                found += 1
                if f"{name}=={version}" not in pins:
                    report.error(f"{rel}: {name}=={version} is not in the inventory")
        elif rel == "rust-toolchain.toml":
            channel = tomllib.loads(path.read_text()).get("toolchain", {}).get("channel")
            found += 1
            if channel not in pins:
                report.error(f"{rel}: Rust toolchain {channel} is not in the inventory")
    report.ok(f"{found} pins found in the repository were compared with the inventory")

    # Inventory -> repository. A "pinned" entry must be pinned in every file it
    # names. A "proposed" entry is pinned in an open pull request, so on another
    # branch a named file may be missing or may not carry the pin yet.
    for pin, c in sorted(by_pin.items(), key=lambda item: item[1]["name"]):
        named = c.get("pinned_in", [])
        missing = [p for p in named if not (ROOT / p).is_file()]
        without_pin = [p for p in named if p not in missing and
                       pin not in (ROOT / p).read_text(encoding="utf-8", errors="replace")]
        if c["status"] == "pinned":
            if missing:
                report.error(f"{c['name']}: status pinned but {', '.join(missing)} does not exist")
            for rel in without_pin:
                report.error(f"{c['name']}: pin not found in {rel}")
        else:
            for rel in missing:
                print(f"note  {c['name']}: {rel} is not on this branch (status {c['status']})")
            for rel in without_pin:
                print(f"note  {c['name']}: {rel} does not carry the pin on this branch (status {c['status']})")
            if c["status"] == "proposed" and named and not missing and not without_pin:
                report.warn(f"{c['name']}: pinned in every pinned_in file; set status to pinned")


# --- online license watch ---------------------------------------------------------------------

def fetch_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "license-watch (morrow-glow)"})
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as response:  # noqa: S310 (fixed https hosts)
        return json.load(response)


def pypi_license(info: dict) -> str:
    if info.get("license_expression"):
        return info["license_expression"]
    lic = (info.get("license") or "").strip()
    if lic and len(lic) <= MAX_LICENSE_NAME_CHARS and "\n" not in lic:
        return lic
    for classifier in info.get("classifiers", []):
        if classifier.startswith("License :: "):
            return classifier.split(" :: ")[-1]
    return lic[:MAX_LICENSE_NAME_CHARS]


def upstream_licenses(c: dict) -> tuple[str, str | None, str | None]:
    """Return (license at recorded version, latest version, license at latest)."""
    watch = c["watch"]
    method = watch["method"]
    version = str(c["version"])
    exact = bool(EXACT_VERSION.match(version))
    if method == "pypi":
        pkg = urllib.parse.quote(watch["package"])
        latest = fetch_json(f"https://pypi.org/pypi/{pkg}/json")["info"]
        at = fetch_json(f"https://pypi.org/pypi/{pkg}/{version}/json")["info"] if exact else latest
        return pypi_license(at), latest["version"], pypi_license(latest)
    if method == "crates":
        crate = urllib.parse.quote(watch["crate"])
        meta = fetch_json(f"https://crates.io/api/v1/crates/{crate}")
        versions = {v["num"]: v for v in meta["versions"]}
        latest = meta["crate"]["max_stable_version"]
        at = versions[version] if exact else versions[latest]
        return at["license"], latest, versions[latest]["license"]
    if method == "npm":
        pkg = urllib.parse.quote(watch["package"], safe="@")
        latest = fetch_json(f"https://registry.npmjs.org/{pkg}/latest")
        at = fetch_json(f"https://registry.npmjs.org/{pkg}/{version}") if exact else latest
        return at.get("license", ""), latest.get("version"), latest.get("license", "")
    if method == "oci-label":
        ref = watch["ref"]
        present = subprocess.run(["docker", "image", "inspect", ref], capture_output=True).returncode == 0
        if not (present and "@sha256:" in ref):  # a digest is immutable; a tag may have moved
            subprocess.run(["docker", "pull", "-q", ref], check=True, capture_output=True)
        labels = json.loads(subprocess.run(
            ["docker", "image", "inspect", "--format", "{{json .Config.Labels}}", ref],
            check=True, capture_output=True).stdout or b"null") or {}
        return labels.get(watch["label"], ""), None, None
    raise ValueError(method)


def license_watch(components: list[dict], report: Report) -> None:
    today = dt.date.today()
    for c in components:
        watch = c.get("watch")
        if not isinstance(watch, dict):
            continue
        # What the source is expected to answer: the license, or upstream's own words for it.
        name, recorded = c["name"], c.get("upstream_license", c["license"])
        if watch["method"] == "manual":
            age = (today - c["license_checked"]).days
            msg = f"{name}: manual check at {watch['url']} (last {c['license_checked']}, {age} days ago)"
            if age > MANUAL_MAX_AGE_DAYS:
                report.warn(msg + f"; older than {MANUAL_MAX_AGE_DAYS} days")
            else:
                print(f"manual {msg}")
            continue
        try:
            at_version, latest, at_latest = upstream_licenses(c)
        except (urllib.error.URLError, TimeoutError, KeyError, OSError,
                subprocess.CalledProcessError, json.JSONDecodeError) as exc:
            report.unchecked.append(name)
            print(f"ERROR {name}: could not fetch upstream license ({type(exc).__name__}: {exc})")
            continue
        if normalize(at_version) != normalize(recorded):
            report.error(f"{name} {c['version']}: upstream reports '{at_version}', inventory records '{recorded}'")
        else:
            report.ok(f"{name} {c['version']}: {recorded}")
        if at_latest is not None and normalize(at_latest) != normalize(recorded):
            report.warn(f"{name}: latest release {latest} reports '{at_latest}' (recorded '{recorded}')")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--online", action="store_true",
                        help="also compare recorded licenses with PyPI, crates.io, npm and image labels")
    args = parser.parse_args()

    data = tomllib.loads(INVENTORY.read_text(encoding="utf-8"))
    components = data.get("component", [])
    report = Report()
    if data.get("schema") != 1:
        report.error("inventory: unsupported schema version")
    check_schema(components, report)
    check_coverage(components, report)
    check_pins(components, report)
    if args.online:
        license_watch(components, report)

    print(f"\n{len(components)} entries; {len(report.errors)} failure(s), "
          f"{len(report.warnings)} warning(s), {len(report.unchecked)} not checked")
    if report.errors:
        return 1
    if report.unchecked:
        return EXIT_USAGE
    return 0


if __name__ == "__main__":
    sys.exit(main())
