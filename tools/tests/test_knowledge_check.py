"""Tests of tools/knowledge_check.py: the shipped vocabulary passes, and each
kind of wrong claim is reported (a missing path, an undefined or wrongly typed
reference, a part without state or code, an unlisted decision record)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import knowledge_check as kc  # noqa: E402

HEAD = """@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix p: <https://example.org/morrow-glow/project#> .
p:Test a p:Test ; rdfs:label "suite" ; p:path "tests" .
p:ADR-0001 a p:Decision ; p:path "docs/adr/0001-first.md" .
"""


class KnowledgeCheck(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "tests").mkdir()
        (self.root / "src").mkdir()
        (self.root / "docs" / "adr").mkdir(parents=True)
        (self.root / "docs" / "adr" / "0001-first.md").write_text("x")
        (self.root / "docs" / "adr" / "0000-template.md").write_text("x")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_check(self, body: str) -> list[str]:
        return kc.check(HEAD + body, self.root, self.root / "docs" / "adr")

    def test_shipped_vocabulary_passes(self) -> None:
        text = kc.DEFAULT_FILE.read_text(encoding="utf-8")
        self.assertEqual(kc.check(text, kc.ROOT, kc.ADR_DIR), [])
        _, triples = kc.parse(text)
        self.assertGreater(len(triples), 300, "the file was read, not skipped")

    def test_valid_part(self) -> None:
        body = 'p:X a p:Service ; rdfs:label "x" ; p:state "implemented" ; p:implementedBy "src" ; p:testedBy p:Test ; p:decidedBy p:ADR-0001 .\n'
        self.assertEqual(self.run_check(body), [])

    def test_missing_path(self) -> None:
        body = 'p:X a p:Service ; rdfs:label "x" ; p:state "implemented" ; p:implementedBy "src/gone.rs" .\n'
        self.assertIn("no such file", "\n".join(self.run_check(body)))

    def test_path_outside_repository(self) -> None:
        body = 'p:X a p:Service ; rdfs:label "x" ; p:state "implemented" ; p:implementedBy "../etc" .\n'
        self.assertIn("inside the repository", "\n".join(self.run_check(body)))

    def test_undefined_and_wrongly_typed_references(self) -> None:
        body = 'p:X a p:Service ; rdfs:label "x" ; p:state "planned" ; p:testedBy p:Nothing ; p:decidedBy p:Test .\n'
        out = "\n".join(self.run_check(body))
        self.assertIn("p:Nothing: not defined", out)
        self.assertIn("expected Decision", out)

    def test_state_and_code_required(self) -> None:
        out = "\n".join(self.run_check('p:X a p:Screen ; rdfs:label "x" ; p:state "done" .\np:Y a p:Screen ; rdfs:label "y" ; p:state "partial" .\n'))
        self.assertIn("p:X: needs exactly one state", out)
        self.assertIn("p:Y: is partial but names no code", out)

    def test_unlisted_decision_record(self) -> None:
        (self.root / "docs" / "adr" / "0002-second.md").write_text("x")
        self.assertIn("0002-second.md: decision record not listed", "\n".join(self.run_check("")))

    def test_decision_path_must_match_its_number(self) -> None:
        out = self.run_check('p:ADR-0002 a p:Decision ; p:path "docs/adr/0001-first.md" .\n')
        self.assertIn("p:ADR-0002: needs one path", "\n".join(out))

    def test_unsupported_syntax_is_an_error(self) -> None:
        with self.assertRaises(kc.ParseError):
            kc.parse(HEAD + "p:X p:y [ p:z 1 ] .\n")


if __name__ == "__main__":
    unittest.main()
