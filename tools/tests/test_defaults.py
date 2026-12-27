"""Unit tests for tools/defaults.py (ADR-0022)."""

from __future__ import annotations

import importlib.util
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

    def test_no_secrets_no_duplicates(self) -> None:
        self.assertTrue(any("secret" in p for p in problems("# T.\n# Source: x.\nMG_API_TOKEN_SECONDS=5\n")))
        twice = "# P.\n# Source: x.\nMG_WEB_PORT=1\n\n# P.\n# Source: x.\nMG_WEB_PORT=2\n"
        self.assertTrue(any("twice" in p for p in problems(twice)))


class Render(unittest.TestCase):
    def setUp(self) -> None:
        self.values = defaults.parse(GOOD)[0]

    def test_rust_doc_comments_and_types(self) -> None:
        out = defaults.render_rust(self.values)
        self.assertIn("/// Web UI port.\n/// Source: ADR-0019.\npub const WEB_PORT: u16 = 8000;", out)
        self.assertIn('pub const PRODUCT_IMAGE: &str = "morrow-glow:local";', out)

    def test_python_and_typescript(self) -> None:
        self.assertIn('WEB_PORT: int = 8000\n"""Web UI port.\nSource: ADR-0019.\n"""', defaults.render_python(self.values))
        self.assertIn("/**\n * Web UI port.\n * Source: ADR-0019.\n */\nexport const WEB_PORT = 8000;", defaults.render_typescript(self.values))

    def test_committed_modules_match_the_file(self) -> None:
        values, found = defaults.parse(defaults.SOURCE.read_text(encoding="utf-8"))
        self.assertEqual(found, [])
        for path, content in defaults.outputs(values).items():
            self.assertEqual(path.read_text(encoding="utf-8"), content, path)


if __name__ == "__main__":
    unittest.main()
