"""Unit tests of the checksum helpers in deployments/compose/backup/lib.sh.

The end-to-end test (deployments/compose/tests/backup-restore.sh) needs Docker and
runs by hand; this one runs on every commit that changes the backup.
"""

from __future__ import annotations

import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path

COMPOSE = Path(__file__).resolve().parents[2]


def lib(call: str, *args: str) -> str:
    script = f'set -eu; dir=$1; shift; . "$dir/backup/lib.sh"; {call} "$@"'
    done = subprocess.run(["sh", "-c", script, "sh", str(COMPOSE), *args], capture_output=True, text=True, check=True)
    return done.stdout


class Checksums(unittest.TestCase):
    def test_sha256_prints_only_the_hash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a file"
            path.write_bytes(b"backup")
            self.assertEqual(lib("sha256", str(path)), hashlib.sha256(b"backup").hexdigest() + "\n")

    def test_pinned_prints_the_hash_of_one_entry(self) -> None:
        lines = (COMPOSE / "backup" / "age.sha256").read_text(encoding="utf-8").splitlines()
        entries = dict(reversed(line.split()) for line in lines if line and not line.startswith("#"))
        self.assertGreater(len(entries), 0)
        for name, digest in entries.items():
            self.assertEqual(lib("pinned", name), digest + "\n", name)


if __name__ == "__main__":
    unittest.main()
