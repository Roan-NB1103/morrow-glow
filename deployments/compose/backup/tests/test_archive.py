"""Unit tests of the backup archive format (deployments/compose/backup/archive.py).

Run from the repository root:

    python3 -m unittest discover -s deployments/compose/backup/tests -v

Encryption (age) and the Playground services are covered by
deployments/compose/tests/backup-restore.sh.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import stat
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("archive", HERE.parent / "archive.py")
assert SPEC and SPEC.loader
archive = importlib.util.module_from_spec(SPEC)
sys.modules["archive"] = archive
SPEC.loader.exec_module(archive)

FILES = {
    "compose.env": b"MG_POSTGRES_PASSWORD=syntheticTestValue1\n",
    "polaris.dump": b"PGDMP synthetic\x00\x01",
    "objects/warehouse/bronze/orders/metadata/00000-a.metadata.json": b'{"format-version": 2}',
    "objects/warehouse/bronze/orders/data/part 0.parquet": b"PAR1" + bytes(range(256)) * 9,
    "objects/warehouse/gold/naïve-ünïcode.json": b"{}",
    "models/silver/my_orders.sql": b"select 1 as order_id",
    "models/silver/my_orders.json": b'{"key": ["order_id"]}',
    "models/previous/gold/total.sql": b"select 1 as one",
    "models/pipelines/mine.json": b"{}",
    "models/meanings/silver/my_orders.json": b"{}",
    "models/metrics/sold.json": b"{}",
    "models/previous/metrics/sold.json": b"{}",
    "models/charts/0123456789ab.json": b"{}",
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def manifest_for(files: dict[str, bytes], **override: Any) -> bytes:
    manifest = {
        "format": archive.FORMAT,
        "version": archive.VERSION,
        "created": "2026-12-13T00:00:00Z",
        "project": "test",
        "tools": {},
        "files": {n: {"size": len(d), "sha256": sha(d)} for n, d in files.items()},
    }
    manifest.update(override)
    return json.dumps(manifest).encode()


def regular(name: str, data: bytes) -> tuple[tarfile.TarInfo, bytes]:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    return info, data


def build(members: list[tuple[tarfile.TarInfo, bytes]]) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for info, data in members:
            tar.addfile(info, io.BytesIO(data) if info.isreg() else None)
    return out.getvalue()


def valid_members(files: dict[str, bytes] = FILES) -> list[tuple[tarfile.TarInfo, bytes]]:
    return [regular(archive.MANIFEST, manifest_for(files))] + [regular(n, d) for n, d in files.items()]


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.dest = self.tmp / "dest"
        self.dest.mkdir()

    def stage(self, files: dict[str, bytes] = FILES) -> Path:
        stage = self.tmp / "stage"
        for name, data in files.items():
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return stage

    def unpack(self, data: bytes) -> dict[str, Any]:
        result: dict[str, Any] = archive.unpack(io.BytesIO(data), self.dest)
        return result

    def refused(self, data: bytes, message: str) -> None:
        with self.assertRaisesRegex(archive.Invalid, message):
            self.unpack(data)


class ModelFilesTest(Case):
    def test_refuses_what_the_editor_could_not_have_written(self) -> None:
        for name, data in (
            ("silver/a.sql", b"\xff"),
            ("silver/a.sql", b"-" * (archive.MODEL_MAX_BYTES + 1)),
            ("silver/a.json", b"[" * archive.MODEL_MAX_BYTES),
            ("silver/a.json", b"[]"),
            ("pipelines/a.json", b"{"),
        ):
            with self.subTest(name=name, data=data[:9]):
                for path in sorted(self.dest.rglob("*"), reverse=True):
                    path.unlink() if path.is_file() else path.rmdir()
                self.refused(build(valid_members({**FILES, f"models/{name}": data})), f"models/{name}: ")


class PackTest(Case):
    def pack(self, stage: Path) -> bytes:
        out = io.BytesIO()
        archive.pack(stage, "proj", {"age": "1.4.0"}, out)
        return out.getvalue()

    def test_round_trip(self) -> None:
        data = self.pack(self.stage())
        manifest = self.unpack(data)
        self.assertEqual(manifest["project"], "proj")
        self.assertEqual(manifest["tools"], {"age": "1.4.0"})
        for name, content in FILES.items():
            path = self.dest / name
            self.assertEqual(path.read_bytes(), content, name)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600, name)
        for root, dirs, _ in os.walk(self.dest):
            for d in dirs:
                self.assertEqual(stat.S_IMODE((Path(root) / d).stat().st_mode), 0o700, d)
        self.assertFalse((self.dest / archive.MANIFEST).exists())

    def test_layout_is_fixed(self) -> None:
        data = self.pack(self.stage())
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            members = tar.getmembers()
        names = [m.name for m in members]
        self.assertEqual(names[0], archive.MANIFEST)
        self.assertEqual(names[1:], sorted(FILES))
        for m in members:
            self.assertTrue(m.isreg())
            self.assertEqual((m.uid, m.gid, m.uname, m.gname, m.mode), (0, 0, "", "", 0o600))
            self.assertEqual(m.mtime, members[0].mtime)

    def test_refuses_symlink(self) -> None:
        stage = self.stage()
        (stage / "objects" / "link").symlink_to(stage / "compose.env")
        with self.assertRaisesRegex(archive.Invalid, "not a regular file"):
            self.pack(stage)

    def test_refuses_unexpected_name(self) -> None:
        stage = self.stage()
        (stage / "notes.txt").write_text("x")
        with self.assertRaisesRegex(archive.Invalid, "name not allowed"):
            self.pack(stage)

    def test_only_what_people_wrote_is_a_model(self) -> None:
        for name in ("build/silver__a.sql", "metrics/a.sql", "meanings/a.json", "charts/a.json", "charts/../a.json", "bronze/a.sql", "gold/A.sql", "gold/a.yml", "pipelines/a.sql", "gold/../a.sql", "a.sql", f"gold/{'a' * 64}.sql"):
            self.assertFalse(archive.valid_name(f"models/{name}"), name)

    def test_requires_catalog_and_secrets(self) -> None:
        files = {n: d for n, d in FILES.items() if n != "polaris.dump"}
        with self.assertRaisesRegex(archive.Invalid, "polaris.dump"):
            self.pack(self.stage(files))

    def test_refuses_secrets_file_a_restore_refuses(self) -> None:
        files = dict(FILES)
        files["compose.env"] = b"MG_POSTGRES_PASSWORD=edited by hand\n"
        with self.assertRaisesRegex(archive.Invalid, "compose.env line 1"):
            self.pack(self.stage(files))

    def test_empty_object_store(self) -> None:
        files = {n: FILES[n] for n in archive.FIXED}
        summary = archive.summary(self.unpack(self.pack(self.stage(files))))
        self.assertEqual((summary["files"], summary["objects"]), (2, 0))


class UnpackTest(Case):
    def test_valid(self) -> None:
        self.unpack(build(valid_members()))
        self.assertEqual((self.dest / "compose.env").read_bytes(), FILES["compose.env"])

    def test_destination_must_be_empty(self) -> None:
        (self.dest / "x").write_text("x")
        self.refused(build(valid_members()), "not empty")

    def test_manifest_first(self) -> None:
        members = valid_members()
        self.refused(build(members[1:] + members[:1]), "first member")

    def test_other_format(self) -> None:
        members = valid_members()
        members[0] = regular(archive.MANIFEST, manifest_for(FILES, format="something-else"))
        self.refused(build(members), "not a morrow-glow")

    def test_other_version(self) -> None:
        members = valid_members()
        members[0] = regular(archive.MANIFEST, manifest_for(FILES, version=2))
        self.refused(build(members), "version 2")

    def test_manifest_not_json(self) -> None:
        members = valid_members()
        members[0] = regular(archive.MANIFEST, b"\xff not json")
        self.refused(build(members), "not JSON")

    def test_unlisted_file(self) -> None:
        self.refused(build(valid_members() + [regular("objects/extra", b"x")]), "not listed")

    def test_duplicate(self) -> None:
        members = valid_members()
        self.refused(build(members + [members[1]]), "twice|cannot be written")

    def test_size_mismatch(self) -> None:
        members = valid_members()
        members[1] = regular(members[1][0].name, members[1][1] + b"!")
        self.refused(build(members), "size")

    def test_content_mismatch(self) -> None:
        members = valid_members()
        name, data = members[1][0].name, members[1][1]
        members[1] = regular(name, bytes([data[0] ^ 1]) + data[1:])
        self.refused(build(members), "SHA-256")

    def test_missing_file(self) -> None:
        self.refused(build(valid_members()[:-1]), "not in the archive")

    def test_missing_fixed_entry(self) -> None:
        files = {n: d for n, d in FILES.items() if n != "compose.env"}
        self.refused(build(valid_members(files)), "compose.env is missing")

    def test_special_members(self) -> None:
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.DIRTYPE, tarfile.FIFOTYPE, tarfile.CHRTYPE):
            with self.subTest(kind=kind):
                info = tarfile.TarInfo("objects/x")
                info.type, info.linkname = kind, "/etc/passwd"
                members = valid_members()
                members.insert(1, (info, b""))
                for child in self.dest.iterdir():
                    child.unlink() if child.is_file() else None
                self.refused(build(members), "only regular files")

    def test_bad_names(self) -> None:
        for name in (
            "/etc/passwd",
            "../escape",
            "objects/../../escape",
            "objects/./x",
            "objects//x",
            "objects/x/",
            "objects/a\nb",
            "objects\\..\\x",
            "compose.env/x",
            "manifest.json",
            "other/file",
        ):
            with self.subTest(name=name):
                files = dict(FILES)
                files[name] = b"x"
                self.refused(build(valid_members(files)), "name not allowed")

    def test_secrets_file(self) -> None:
        for content in (
            b"COMPOSE_FILE=/tmp/x.yaml\n",
            b"MG_RUSTFS_S3_PORT=0.0.0.0:9000\n",
            b"MG_X=a b\n",
            b"MG_X=$(id)\n",
            b"MG_X=ok\r\n",
            b"MG_X=\xc3\xa9\n",
            b"export MG_X=ok\n",
        ):
            with self.subTest(content=content):
                files = dict(FILES)
                files["compose.env"] = content
                for child in sorted(self.dest.rglob("*"), reverse=True):
                    child.unlink() if child.is_file() else child.rmdir()
                self.refused(build(valid_members(files)), "compose.env")
        archive.check_secrets_file(b"# Generated\n\nMG_A=abc123\nMG_B_2=XYZ\n")

    def test_truncated(self) -> None:
        data = build(valid_members())
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            largest = max(tar.getmembers(), key=lambda m: m.size)
        with self.assertRaises((archive.Invalid, tarfile.TarError)):
            self.unpack(data[: largest.offset_data + largest.size // 2])

    def test_empty(self) -> None:
        self.refused(build([]), "empty archive")

    def test_nothing_outside_destination(self) -> None:
        files = dict(FILES)
        files["../escape"] = b"x"
        with contextlib.suppress(archive.Invalid):
            self.unpack(build(valid_members(files)))
        self.assertFalse((self.tmp / "escape").exists())


class UnreferencedTest(Case):
    CURRENT = "00003-c.metadata.json"
    LAYOUT = (
        # A catalog table: older, current and newer metadata files, data, a manifest.
        "warehouse/bronze/orders/metadata/00001-a.metadata.json",
        "warehouse/bronze/orders/metadata/00002-b.metadata.json",
        "warehouse/bronze/orders/metadata/00003-c.metadata.json",
        "warehouse/bronze/orders/metadata/00004-d.metadata.json",
        "warehouse/bronze/orders/metadata/snap-1-1-x.avro",
        "warehouse/bronze/orders/data/part-0.parquet",
        # A table directory that the catalog does not name (created after the dump).
        "warehouse/bronze/returns/metadata/00000-e.metadata.json",
        "warehouse/bronze/returns/data/part-0.parquet",
        # Data of a table that never committed metadata: not a table directory.
        "warehouse/bronze/stray/data/part-0.parquet",
        # Other objects.
        "warehouse/README.txt",
        "other-bucket/notes/metadata.json",
    )

    def objects(self, layout: tuple[str, ...] = LAYOUT) -> Path:
        root = self.tmp / "objects"
        for key in layout:
            path = root / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x")
        return root

    def test_rules(self) -> None:
        tables = archive.read_tables(f"bronze.orders s3://warehouse/bronze/orders/metadata/{self.CURRENT}\n")
        keys, dirs = archive.unreferenced(self.objects(), tables)
        self.assertEqual(
            keys,
            [
                "warehouse/bronze/orders/metadata/00004-d.metadata.json",
                "warehouse/bronze/returns/data/part-0.parquet",
                "warehouse/bronze/returns/metadata/00000-e.metadata.json",
            ],
        )
        self.assertEqual(dirs, ["warehouse/bronze/returns"])

    def test_nested_catalog_table_inside_orphan_directory(self) -> None:
        layout = (
            "warehouse/ns/metadata/00000-a.metadata.json",
            "warehouse/ns/data/x.parquet",
            "warehouse/ns/t/metadata/00000-b.metadata.json",
            "warehouse/ns/t/data/y.parquet",
        )
        tables = archive.read_tables("ns.t s3://warehouse/ns/t/metadata/00000-b.metadata.json\n")
        keys, dirs = archive.unreferenced(self.objects(layout), tables)
        self.assertEqual(keys, ["warehouse/ns/data/x.parquet", "warehouse/ns/metadata/00000-a.metadata.json"])
        self.assertEqual(dirs, ["warehouse/ns"])

    def test_versions(self) -> None:
        current = "00009-b.metadata.json"
        for name, expected in (
            ("00009-b.metadata.json", False),
            ("00008-z.metadata.json", False),
            ("00009-a.metadata.json", True),
            ("00009-c.metadata.json", True),
            ("00010-a.metadata.json", True),
            ("100000-a.metadata.json", True),
        ):
            with self.subTest(name=name):
                self.assertEqual(archive.not_older(name, current), expected)
        self.assertFalse(archive.not_older("99999-z.metadata.json", "100000-a.metadata.json"))
        self.assertTrue(archive.not_older("v2.metadata.json", "v1.metadata.json"))

    def test_nothing_unreferenced(self) -> None:
        layout = ("warehouse/a/t/metadata/00000-a.metadata.json", "warehouse/a/t/data/x.parquet")
        tables = archive.read_tables("a.t s3://warehouse/a/t/metadata/00000-a.metadata.json\n\n")
        self.assertEqual(archive.unreferenced(self.objects(layout), tables), ([], []))

    def test_bad_tables_line(self) -> None:
        for line in (
            "a.t",
            "a.t http://x/y/metadata/z.json",
            "a.t s3://bucket/metadata/z.json",
            "a.t s3://b/t/metadata/z.avro",
            "x y z",
        ):
            with self.subTest(line=line), self.assertRaisesRegex(archive.Invalid, "tables line 1"):
                archive.read_tables(line + "\n")

    def test_main(self) -> None:
        tables = self.tmp / "tables.txt"
        tables.write_text(f"bronze.orders s3://warehouse/bronze/orders/metadata/{self.CURRENT}\n")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = archive.main(["unreferenced", str(self.objects()), str(tables)])
        self.assertEqual(code, 0)
        self.assertEqual(len(out.getvalue().splitlines()), 3)
        note = json.loads(err.getvalue())
        self.assertEqual(note["unreferenced_objects"], 3)
        self.assertEqual(note["table_directories_not_in_catalog"], ["warehouse/bronze/returns"])


class MainTest(Case):
    def run_main(self, *args: str) -> tuple[int, str]:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = archive.main(list(args))
        return code, err.getvalue()

    def test_usage(self) -> None:
        self.assertEqual(self.run_main()[0], 2)
        self.assertEqual(self.run_main("unpack", "x")[0], 2)

    def test_invalid_is_1(self) -> None:
        path = self.tmp / "bad.tar"
        path.write_bytes(build([regular("objects/x", b"x")]))
        code, err = self.run_main("unpack", str(path), str(self.dest))
        self.assertEqual(code, 1)
        self.assertIn("first member", err)

    def test_damaged_is_1(self) -> None:
        path = self.tmp / "bad.tar"
        path.write_bytes(b"\x00garbage" * 100)
        self.assertEqual(self.run_main("unpack", str(path), str(self.dest))[0], 1)

    def test_missing_destination_is_1(self) -> None:
        path = self.tmp / "ok.tar"
        path.write_bytes(build(valid_members()))
        self.assertEqual(self.run_main("unpack", str(path), str(self.tmp / "nope"))[0], 1)


if __name__ == "__main__":
    unittest.main()
