"""Unit tests of scripts/render_config.py: which values reach profiles.yml and catalogs.yml."""

from __future__ import annotations

import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))
import render_config  # noqa: E402

SECRETS = {"polaris_writer_secret": "catalogSecret", "rustfs_access_key": "accessKey", "rustfs_secret_key": "secretKey"}


class Render(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        for name, value in SECRETS.items():
            (self.tmp / name).write_text(value + "\n", encoding="utf-8")
        patch = mock.patch.object(render_config, "SECRETS", self.tmp)
        patch.start()
        self.addCleanup(patch.stop)

    def render(self) -> tuple[str, str]:
        profiles, catalogs = self.tmp / "profiles.yml", self.tmp / "catalogs.yml"
        render_config.main("mg_writer", "polaris_writer_secret", str(profiles), str(catalogs))
        for path in (profiles, catalogs):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        return profiles.read_text(encoding="utf-8"), catalogs.read_text(encoding="utf-8")

    def test_shared_values_and_secrets_are_filled_in(self) -> None:
        other = {"MG_POLARIS_CATALOG_CONTAINER_PORT": "18181", "MG_RUSTFS_S3_CONTAINER_PORT": "19000"}
        with mock.patch.object(render_config, "shared_defaults", return_value=other | {"MG_RUSTFS_REGION": "eu-west-1"}):
            profiles, catalogs = self.render()
        for line in (
            "endpoint: rustfs:19000",
            'region: "eu-west-1"',
            "oauth2_server_uri: http://polaris:18181/api/catalog/v1/oauth/tokens",
            'client_secret: "catalogSecret"',
        ):
            self.assertIn(line, profiles)
        self.assertIn("endpoint: http://polaris:18181/api/catalog", catalogs)
        for value in SECRETS.values():
            self.assertNotIn(value, catalogs)

    def test_the_repository_defaults_are_found(self) -> None:
        lines = (REPO / "config" / "defaults.env").read_text(encoding="utf-8").splitlines()
        for name, value in render_config.shared_defaults().items():
            self.assertIn(f"{name}={value}", lines)
        self.assertNotIn("@MG_", "".join(self.render()))

    def test_an_unknown_placeholder_stops(self) -> None:
        template = self.tmp / "template"
        template.write_text("port: @MG_OTHER_PORT@\n", encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "unknown placeholder"):
            render_config.render(template, {})


if __name__ == "__main__":
    unittest.main()
