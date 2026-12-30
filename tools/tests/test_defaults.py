"""Unit tests for tools/defaults.py (ADR-0022)."""

from __future__ import annotations

import importlib.util
import re
import sys
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("defaults", Path(__file__).resolve().parent.parent / "defaults.py")
defaults = importlib.util.module_from_spec(SPEC)
sys.modules["defaults"] = defaults  # dataclasses look the module up
SPEC.loader.exec_module(defaults)

GOOD = """## Ports

# Web UI port.
# Source: ADR-0019.
MG_WEB_PORT=8000

# Image of the product.
# Source: project choice.
MG_PRODUCT_IMAGE=morrow-glow:local
"""


def problems(text: str) -> list[str]:
    return defaults.parse(text)[1]


class Parse(unittest.TestCase):
    def test_good_file(self) -> None:
        values, found = defaults.parse(GOOD)
        self.assertEqual(found, [])
        self.assertEqual([(v.name, v.value) for v in values], [("WEB_PORT", "8000"), ("PRODUCT_IMAGE", "morrow-glow:local")])

    def test_needs_source_and_description(self) -> None:
        self.assertTrue(any("Source:" in p for p in problems("# Web UI port.\nMG_WEB_PORT=8000\n")))
        self.assertTrue(any("description" in p for p in problems("# Source: ADR-0019.\nMG_WEB_PORT=8000\n")))

    def test_needs_unit(self) -> None:
        self.assertTrue(any("unit" in p for p in problems("# Web.\n# Source: x.\nMG_WEB=8000\n")))

    def test_number_in_range(self) -> None:
        self.assertTrue(any("whole number" in p for p in problems("# P.\n# Source: x.\nMG_WEB_PORT=70000\n")))
        self.assertTrue(any("whole number" in p for p in problems("# P.\n# Source: x.\nMG_WEB_PORT=80a\n")))

    def test_names_list(self) -> None:
        self.assertEqual(problems("# E.\n# Source: x.\nMG_ENVIRONMENT_NAMES=dev,staging,prod\n"), [])
        for bad in ("dev staging", "Dev,prod", "dev,,prod", ""):
            found = problems(f"# E.\n# Source: x.\nMG_ENVIRONMENT_NAMES={bad}\n")
            self.assertTrue(any("lowercase names" in p for p in found), bad)

    def test_region_name(self) -> None:
        self.assertEqual(problems("# R.\n# Source: x.\nMG_RUSTFS_REGION=us-east-1\n"), [])
        for bad in ("US-EAST-1", "us east", "", "a" * 33):
            found = problems(f"# R.\n# Source: x.\nMG_RUSTFS_REGION={bad}\n")
            self.assertTrue(any("not a region name" in p for p in found), (bad, found))

    def test_no_secrets_no_duplicates(self) -> None:
        self.assertTrue(any("secret" in p for p in problems("# T.\n# Source: x.\nMG_API_TOKEN_SECONDS=5\n")))
        twice = "# P.\n# Source: x.\nMG_WEB_PORT=1\n\n# P.\n# Source: x.\nMG_WEB_PORT=2\n"
        self.assertTrue(any("twice" in p for p in problems(twice)))


class CommittedFile(unittest.TestCase):
    def test_follows_the_rules(self) -> None:
        values, found = defaults.parse(defaults.SOURCE.read_text(encoding="utf-8"))
        self.assertEqual(found, [])
        self.assertGreater(len(values), 0)

    def test_units_match_the_rust_renderer(self) -> None:
        build = (defaults.ROOT / "crates" / "defaults" / "build.rs").read_text(encoding="utf-8")
        for unit, (rust_type, _) in defaults.UNITS.items():
            self.assertIn(f'("{unit}", "{rust_type}")', build, unit)
        rendered = re.findall(r'^    \("([A-Z_]+)", "[^"]+"\),', build, re.MULTILINE)
        self.assertEqual(rendered, list(defaults.UNITS))

    def test_text_units_match_the_web_renderer(self) -> None:
        # The web renderer lists only the text units; it reads every other value as a whole number.
        script = (defaults.ROOT / "apps" / "web" / "scripts" / "defaults.ts").read_text(encoding="utf-8")
        listed = re.search(r"^const TEXT_UNITS = \[(.*?)\];", script, re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(listed)
        text_units = {f"_{unit}" for unit, (rust_type, _) in defaults.UNITS.items() if rust_type == "&str"}
        self.assertEqual(set(re.findall(r"'([^']+)'", listed.group(1))), text_units)


if __name__ == "__main__":
    unittest.main()
