"""Unit tests of scripts/dbt_runs.py (standard library only):
python3 -m unittest discover -s demo/dagster/tests -p 'test_*.py'"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "dbt_runs.py"
spec = importlib.util.spec_from_file_location("dbt_runs", SCRIPT)
assert spec is not None and spec.loader is not None
dbt_runs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dbt_runs)

T0 = 1_797_000_000 * 10**9  # nanoseconds


def run_dir(root: Path, name: str, age: int, files: dict[str, str] | None = None) -> Path:
    """A run directory whose modification time is T0 - age seconds."""
    path = root / name
    path.mkdir()
    for file, text in (files or {}).items():
        (path / file).parent.mkdir(parents=True, exist_ok=True)
        (path / file).write_text(text)
    t = T0 - age * 10**9
    os.utime(path, ns=(t, t))
    return path


class Prune(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "runs"
        self.root.mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def names(self) -> list[str]:
        return sorted(p.name for p in self.root.iterdir())

    def test_keeps_the_newest_by_modification_time(self) -> None:
        for i in range(6):
            run_dir(self.root, f"mg_retail-000000{i}-abcdef{i}", age=i * 10, files={"run_results.json": "{}"})
        result = dbt_runs.prune(self.root, keep=4)
        self.assertEqual(result["kept"], 4)
        self.assertEqual(result["removed"], ["mg_retail-0000004-abcdef4", "mg_retail-0000005-abcdef5"])
        self.assertEqual(self.names(), [f"mg_retail-000000{i}-abcdef{i}" for i in range(4)])

    def test_the_same_time_is_ordered_by_name(self) -> None:
        for name in ["op-1111111-aaaaaaa", "op-2222222-bbbbbbb", "op-3333333-ccccccc"]:
            run_dir(self.root, name, age=0)
        self.assertEqual(dbt_runs.prune(self.root, keep=2)["removed"], ["op-3333333-ccccccc"])

    def test_other_entries_are_left_alone(self) -> None:
        run_dir(self.root, "op-1111111-aaaaaaa", age=0)
        run_dir(self.root, "op-2222222-bbbbbbb", age=100)
        (self.root / "notes.txt").write_text("x")
        run_dir(self.root, "keep-me", age=500)
        run_dir(self.root, "op-ABCDEF0-1234567", age=500)  # upper-case hex: not dagster-dbt's name
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        (outside / "data").write_text("x")
        (self.root / "op-3333333-ccccccc").symlink_to(outside)
        result = dbt_runs.prune(self.root, keep=1)
        self.assertEqual(result["removed"], ["op-2222222-bbbbbbb"])
        self.assertEqual(result["ignored"], ["keep-me", "notes.txt", "op-3333333-ccccccc", "op-ABCDEF0-1234567"])
        self.assertEqual(self.names(), ["keep-me", "notes.txt", "op-1111111-aaaaaaa", "op-3333333-ccccccc", "op-ABCDEF0-1234567"])
        self.assertTrue((outside / "data").exists())

    def test_run_directory_lengths_come_from_the_defaults_file(self) -> None:
        # config/defaults.env: 7 hex characters per prefix, op names up to 128 characters.
        self.assertEqual((dbt_runs.HEX_CHARS, dbt_runs.OP_NAME_MAX_CHARS), (7, 128))
        self.assertTrue(dbt_runs.RUN_DIR.fullmatch("o" * 128 + "-1111111-aaaaaaa"))
        self.assertFalse(dbt_runs.RUN_DIR.fullmatch("o" * 129 + "-1111111-aaaaaaa"))
        self.assertFalse(dbt_runs.RUN_DIR.fullmatch("op-11111111-aaaaaaa"))
        with self.assertRaises(LookupError):
            dbt_runs._shared_default("MG_NO_SUCH_VALUE")

    def test_links_inside_a_removed_directory_are_not_followed(self) -> None:
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        (outside / "data").write_text("x")
        run_dir(self.root, "op-1111111-aaaaaaa", age=0)
        old = run_dir(self.root, "op-2222222-bbbbbbb", age=100)
        (old / "link").symlink_to(outside)
        t = T0 - 100 * 10**9
        os.utime(old, ns=(t, t))  # the link made it the newest again
        dbt_runs.prune(self.root, keep=1)
        self.assertFalse(old.exists())
        self.assertTrue((outside / "data").exists())

    def test_dry_run_removes_nothing(self) -> None:
        run_dir(self.root, "op-1111111-aaaaaaa", age=0)
        run_dir(self.root, "op-2222222-bbbbbbb", age=100)
        result = dbt_runs.prune(self.root, keep=1, dry_run=True)
        self.assertEqual(result["removed"], ["op-2222222-bbbbbbb"])
        self.assertTrue(result["dry_run"])
        self.assertEqual(len(self.names()), 2)

    def test_fewer_than_keep(self) -> None:
        run_dir(self.root, "op-1111111-aaaaaaa", age=0)
        self.assertEqual(dbt_runs.prune(self.root, keep=50), {"kept": 1, "removed": [], "ignored": [], "dry_run": False})

    def test_command_line(self) -> None:
        run_dir(self.root, "op-1111111-aaaaaaa", age=0)
        run_dir(self.root, "op-2222222-bbbbbbb", age=100)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(dbt_runs.main(["prune", "--keep", "1", str(self.root)]), 0)
        self.assertEqual(json.loads(out.getvalue())["removed"], ["op-2222222-bbbbbbb"])
        for keep in ["0", "10001", "x"]:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as e:
                dbt_runs.main(["prune", "--keep", keep, str(self.root)])
            self.assertEqual(e.exception.code, 2, keep)

    def test_an_unusable_directory(self) -> None:
        (Path(self.tmp.name) / "file").write_text("x")
        (Path(self.tmp.name) / "link").symlink_to(self.root)
        for name in ["missing", "file", "link"]:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(dbt_runs.main(["prune", str(Path(self.tmp.name) / name)]), 2, name)
            self.assertIn("error:", err.getvalue())


class Tar(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "runs"
        self.root.mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def members(self) -> dict[str, bytes]:
        buffer = io.BytesIO()
        count = dbt_runs.write_tar(self.root, buffer)
        buffer.seek(0)
        with tarfile.open(fileobj=buffer, mode="r") as archive:
            found = {m.name: archive.extractfile(m).read() for m in archive.getmembers()}  # type: ignore[union-attr]
        self.assertEqual(count, len(found))
        return found

    def test_only_the_extractors_files(self) -> None:
        run_dir(
            self.root,
            "op-1111111-aaaaaaa",
            age=0,
            files={
                "manifest.json": '{"m": 1}',
                "run_results.json": '{"r": 1}',
                "dbt.log": "values",
                "compiled/model.sql": "select 1",
            },
        )
        run_dir(self.root, "op-2222222-bbbbbbb", age=10, files={"manifest.json": '{"m": 2}'})
        run_dir(self.root, "other", age=0, files={"manifest.json": "{}"})
        self.assertEqual(
            self.members(),
            {
                "op-1111111-aaaaaaa/manifest.json": b'{"m": 1}',
                "op-1111111-aaaaaaa/run_results.json": b'{"r": 1}',
                "op-2222222-bbbbbbb/manifest.json": b'{"m": 2}',
            },
        )

    def test_links_and_fifos_are_skipped(self) -> None:
        secret = Path(self.tmp.name) / "secret.json"
        secret.write_text("secret")
        run = run_dir(self.root, "op-1111111-aaaaaaa", age=0, files={"run_results.json": "{}"})
        (run / "manifest.json").symlink_to(secret)
        fifo_run = run_dir(self.root, "op-2222222-bbbbbbb", age=0)
        os.mkfifo(fifo_run / "manifest.json")
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        (outside / "manifest.json").write_text("secret")
        (self.root / "op-3333333-ccccccc").symlink_to(outside)
        result: list[dict[str, bytes]] = []
        worker = threading.Thread(target=lambda: result.append(self.members()), daemon=True)
        worker.start()
        worker.join(10)
        self.assertFalse(worker.is_alive(), "a FIFO blocked the archive")
        self.assertEqual(result, [{"op-1111111-aaaaaaa/run_results.json": b"{}"}])


if __name__ == "__main__":
    unittest.main()
