"""The plaintext side of a Playground backup (ADR-0010): manifest, tar, safe unpack.

  archive.py pack STAGE PROJECT TOOLS_JSON
      Writes STAGE/manifest.json (every file's size and SHA-256) and a tar of
      STAGE to stdout: manifest.json first, then the files in name order, with
      fixed owner, mode and time. scripts/backup.sh pipes it into age.

  archive.py unpack TAR DEST
      Reads a decrypted backup and writes its files under DEST (which must be
      empty). The archive is untrusted: anyone who holds the public key can
      make one. Only regular files are accepted, only at the names the
      manifest lists (compose.env, polaris.dump, objects/..., models/...), each once, with
      the size and SHA-256 the manifest gives; nothing is written outside
      DEST. compose.env may hold only MG_NAME=VALUE lines and comments.
      Prints the manifest's summary as JSON.

  archive.py unreferenced OBJECTS TABLES
      Lists, one per line, the object keys under OBJECTS (BUCKET/KEY) that a
      restore must not put back, given TABLES: one line per table of the
      restored catalog, "NAMESPACE.TABLE s3://BUCKET/.../metadata/FILE.json".
      (1) Every file of a table directory (one holding metadata/*.json) that
      no catalog table points to; (2) in each catalog table's metadata
      directory, the other .json files of the same or a later version than
      its current metadata file. Writers that register a table from its storage location when the
      catalog lacks it (dlt takes the last metadata file by name) would
      otherwise revive files written after the catalog dump. Prints a summary
      to stderr.

Exit codes: 0 ok, 1 invalid or damaged archive, 2 usage error. Standard
library only; Python 3.11+.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
import tarfile
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

FORMAT = "morrow-glow-playground-backup"
VERSION = 1
MANIFEST = "manifest.json"
FIXED = ("compose.env", "polaris.dump")
# Object keys are kept as rclone wrote them; refuse control characters and
# anything that could be read as a path outside the objects directory.
OBJECT = re.compile(r"objects/[^\x00-\x1f\x7f\\]+")
MAX_FILES = 1_000_000
# What people saved in the model editor: SQL text, its key, own pipelines, what
# their tables mean, metrics and charts (ADR-0024 to ADR-0026). Not the dbt models made from them (build/): dbt runs
# those with the writer's credentials, and an archive is not authenticated.
# The editor makes them again, with all its checks.
MODEL = re.compile(
    r"models/(pipelines/[a-z][a-z0-9_]*\.json|(previous/)?("
    r"(gold|silver)/[a-z][a-z0-9_]*\.(sql|json)|meanings/(gold|silver)/[a-z][a-z0-9_]*\.json|"
    r"metrics/[a-z][a-z0-9_]*\.json|charts/[0-9a-f]{12}\.json))"
)
# As the editor accepts them (MG_MODEL_NAME_MAX_CHARS and MG_MODEL_SQL_MAX_BYTES in config/defaults.env).
MODEL_NAME_MAX_CHARS = 63
MODEL_MAX_BYTES = 65536
CHUNK = 1 << 20
# The manifest lists every file with its size and SHA-256; far above any
# Playground's (estimated: about 200 bytes per file).
MAX_MANIFEST_BYTES = 64 << 20
# Exit status for a usage error (as Rust's EXIT_USAGE).
EXIT_USAGE = 2


class Invalid(Exception):
    """The archive is not a valid backup of this format."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(CHUNK):
            digest.update(block)
    return digest.hexdigest()


def valid_name(name: str) -> bool:
    parts = PurePosixPath(name).parts
    if not parts or name.startswith("/") or any(p in ("", ".", "..") for p in name.split("/")):
        return False
    if MODEL.fullmatch(name):
        return len(PurePosixPath(name).stem) <= MODEL_NAME_MAX_CHARS
    return name in FIXED or bool(OBJECT.fullmatch(name))


def stage_files(stage: Path) -> list[str]:
    names = []
    for root, dirs, files in os.walk(stage):
        dirs.sort()
        for name in files:
            path = Path(root) / name
            rel = path.relative_to(stage).as_posix()
            if rel == MANIFEST:
                continue
            if path.is_symlink() or not path.is_file():
                raise Invalid(f"{rel}: not a regular file")
            if not valid_name(rel):
                raise Invalid(f"{rel}: name not allowed in a backup")
            names.append(rel)
    missing = [n for n in FIXED if n not in names]
    if missing:
        raise Invalid(f"missing from the staging directory: {', '.join(missing)}")
    # Refuse now what a restore would refuse, so that no backup is written that cannot be restored.
    check_secrets_file((stage / "compose.env").read_bytes())
    return sorted(names)


def pack(stage: Path, project: str, tools: dict[str, str], out: BinaryIO) -> dict[str, Any]:
    names = stage_files(stage)
    created = dt.datetime.now(dt.UTC).replace(microsecond=0)
    files: dict[str, dict[str, Any]] = {n: {"size": (stage / n).stat().st_size, "sha256": sha256_file(stage / n)} for n in names}
    manifest: dict[str, Any] = {
        "format": FORMAT,
        "version": VERSION,
        "created": created.isoformat().replace("+00:00", "Z"),
        "project": project,
        "tools": tools,
        "files": files,
    }
    data = (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode()
    (stage / MANIFEST).write_bytes(data)
    mtime = int(created.timestamp())

    def info(name: str, size: int) -> tarfile.TarInfo:
        member = tarfile.TarInfo(name)
        member.size, member.mode, member.mtime = size, 0o600, mtime
        member.uid = member.gid = 0
        member.uname = member.gname = ""
        return member

    with tarfile.open(fileobj=out, mode="w|", format=tarfile.PAX_FORMAT) as tar:
        tar.addfile(info(MANIFEST, len(data)), io.BytesIO(data))
        for name in names:
            with (stage / name).open("rb") as handle:
                tar.addfile(info(name, files[name]["size"]), handle)
    return manifest


def read_manifest(data: bytes) -> dict[str, Any]:
    try:
        manifest = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Invalid(f"{MANIFEST} is not JSON: {exc}") from None
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise Invalid("not a morrow-glow Playground backup")
    if manifest.get("version") != VERSION:
        raise Invalid(f"backup format version {manifest.get('version')!r} is not supported (expected {VERSION})")
    files = manifest.get("files")
    if not isinstance(files, dict) or len(files) > MAX_FILES:
        raise Invalid(f"{MANIFEST}: bad file list")
    for name, entry in files.items():
        if not valid_name(name):
            raise Invalid(f"{MANIFEST}: name not allowed: {name!r}")
        if not (
            isinstance(entry, dict)
            and isinstance(entry.get("size"), int)
            and entry["size"] >= 0
            and isinstance(entry.get("sha256"), str)
            and re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])
        ):
            raise Invalid(f"{MANIFEST}: bad entry for {name}")
    for name in FIXED:
        if name not in files:
            raise Invalid(f"{MANIFEST}: {name} is missing")
    return manifest


def check_secrets_file(data: bytes) -> None:
    """Refuse a secrets file with anything but MG_NAME=VALUE lines ([A-Za-z0-9] values) and comments.

    The restored file is passed to docker compose as an environment file; an
    archive is not authenticated, so it must not set other variables.
    """
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        raise Invalid("compose.env is not ASCII") from None
    for number, line in enumerate(text.split("\n"), 1):
        if line and not line.startswith("#") and not re.fullmatch(r"MG_[A-Z0-9_]+=[A-Za-z0-9]+", line):
            raise Invalid(f"compose.env line {number}: only MG_NAME=VALUE lines and comments are allowed")


def check_model_file(name: str, path: Path) -> None:
    """Refuse what the model editor could not have written: it reads these files at every start."""
    if path.stat().st_size > MODEL_MAX_BYTES:
        raise Invalid(f"{name}: larger than a saved model can be")
    try:
        text = path.read_text(encoding="utf-8")
        if name.endswith(".json") and not isinstance(json.loads(text), dict):
            raise ValueError
    except (ValueError, RecursionError):
        raise Invalid(f"{name}: not a file of the model editor") from None


def make_dirs(dest: Path, directory: Path) -> None:
    """Create the directories between DEST and DIRECTORY, each with mode 0700."""
    path = dest
    for part in directory.relative_to(dest).parts:
        path = path / part
        if not path.is_dir() or path.is_symlink():
            path.mkdir(mode=0o700)
            path.chmod(0o700)


def unpack(source: BinaryIO, dest: Path) -> dict[str, Any]:
    if any(dest.iterdir()):
        raise Invalid(f"{dest} is not empty")
    manifest: dict[str, Any] | None = None
    seen: set[str] = set()
    with tarfile.open(fileobj=source, mode="r|") as tar:
        for member in tar:
            if not member.isreg():
                raise Invalid(f"{member.name!r}: only regular files are allowed")
            handle = tar.extractfile(member)
            if handle is None:
                raise Invalid(f"{member.name!r}: unreadable")
            if manifest is None:
                if member.name != MANIFEST or member.size > MAX_MANIFEST_BYTES:
                    raise Invalid(f"the first member must be {MANIFEST}")
                manifest = read_manifest(handle.read())
                continue
            name = member.name
            entry = manifest["files"].get(name)
            if entry is None:
                raise Invalid(f"{name!r} is not listed in {MANIFEST}")
            if name in seen:
                raise Invalid(f"{name!r} appears twice")
            if member.size != entry["size"]:
                raise Invalid(f"{name}: size {member.size} differs from the manifest ({entry['size']})")
            seen.add(name)
            target = dest.joinpath(*PurePosixPath(name).parts)
            if not target.resolve().is_relative_to(dest.resolve()):
                raise Invalid(f"{name!r} points outside the destination")
            digest = hashlib.sha256()
            try:
                make_dirs(dest, target.parent)
                fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            except OSError as exc:
                raise Invalid(f"{name!r}: cannot be written: {exc.strerror}") from None
            with os.fdopen(fd, "wb") as out:
                while block := handle.read(CHUNK):
                    digest.update(block)
                    out.write(block)
            if digest.hexdigest() != entry["sha256"]:
                raise Invalid(f"{name}: SHA-256 differs from the manifest")
            if name == "compose.env":
                check_secrets_file(target.read_bytes())
            if name.startswith("models/"):
                check_model_file(name, target)
    if manifest is None:
        raise Invalid("empty archive")
    missing = sorted(set(manifest["files"]) - seen)
    if missing:
        raise Invalid(f"listed in {MANIFEST} but not in the archive: {', '.join(missing[:5])}")
    return manifest


def read_tables(text: str) -> dict[str, str]:
    """Map each catalog table's directory (BUCKET/PATH) to its current metadata file name."""
    tables: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        match line.split():
            case [_name, location]:
                found = re.fullmatch(r"s3://(?P<dir>[^/]+/(?:[^/]+/)*?[^/]+)/metadata/(?P<file>[^/]+\.json)", location)
            case _:
                found = None
        if found is None:
            raise Invalid(f"tables line {number}: expected 'NAMESPACE.TABLE s3://BUCKET/.../metadata/FILE.json'")
        tables[found["dir"]] = found["file"]
    return tables


def not_older(name: str, current: str) -> bool:
    """True if metadata file NAME is not the CURRENT one and not of an older version.

    Iceberg names metadata files VERSION-UUID.metadata.json. A file of the same
    or a later version than the current one is unreferenced (a commit after the
    catalog dump, or a commit that lost). Names without a version number are
    compared as text, as dlt picks the last name.
    """
    if name == current:
        return False
    a, b = re.match(r"(\d+)-", name), re.match(r"(\d+)-", current)
    if a and b:
        return int(a.group(1)) >= int(b.group(1))
    return name > current


def unreferenced(objects: Path, tables: dict[str, str]) -> tuple[list[str], list[str]]:
    """Object keys a restore must not put back, and the table directories they come from."""
    keys = sorted(p.relative_to(objects).as_posix() for p in objects.rglob("*") if p.is_file())
    # Table directories: every parent of a "metadata" directory that holds a .json file.
    table_dirs = set(tables)
    for key in keys:
        parts = key.split("/")
        match parts:
            case [*table_dir, "metadata", file] if table_dir and file.endswith(".json"):
                table_dirs.add("/".join(table_dir))
    orphan_dirs: set[str] = set()
    result = []
    for key in keys:
        # The deepest table directory that holds this key decides.
        owner = max((d for d in table_dirs if key.startswith(d + "/")), key=len, default=None)
        if owner is None:
            continue
        if owner not in tables:
            orphan_dirs.add(owner)
            result.append(key)
            continue
        rest = key[len(owner) + 1 :]
        name = rest.removeprefix("metadata/")
        if name != rest and "/" not in name and name.endswith(".json") and not_older(name, tables[owner]):
            result.append(key)
    return result, sorted(orphan_dirs)


def summary(manifest: dict[str, Any]) -> dict[str, Any]:
    files = manifest["files"]
    objects = [n for n in files if n.startswith("objects/")]
    return {
        "created": manifest.get("created"),
        "project": manifest.get("project"),
        "tools": manifest.get("tools"),
        "files": len(files),
        "objects": len(objects),
        "model_files": sum(n.startswith("models/") for n in files),
        "bytes": sum(e["size"] for e in files.values()),
    }


def main(argv: list[str]) -> int:
    try:
        match argv:
            case ["pack", stage, project, tools_json]:
                tools = json.loads(tools_json)
                manifest = pack(Path(stage), project, tools, sys.stdout.buffer)
                print(json.dumps(summary(manifest), sort_keys=True), file=sys.stderr)
                return 0
            case ["unpack", tar_path, dest]:
                with open(tar_path, "rb") as source:
                    manifest = unpack(source, Path(dest))
                print(json.dumps(summary(manifest), sort_keys=True))
                return 0
            case ["unreferenced", objects, tables_file]:
                tables = read_tables(Path(tables_file).read_text())
                keys, dirs = unreferenced(Path(objects), tables)
                for key in keys:
                    print(key)
                note = {
                    "catalog_tables": len(tables),
                    "unreferenced_objects": len(keys),
                    "table_directories_not_in_catalog": dirs,
                }
                print(json.dumps(note, sort_keys=True), file=sys.stderr)
                return 0
    except Invalid as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except tarfile.TarError as exc:
        print(f"error: damaged archive: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(__doc__, file=sys.stderr)
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
