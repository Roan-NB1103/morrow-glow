"""Tests of tools/knowledge_check.py: the shipped vocabulary passes, and each
kind of wrong claim is reported (a missing path, an undefined or wrongly typed
reference, a part without state or code, an unlisted decision record, an
interface without its specification or missing from interfaces.md, a route of
openapi.json not named there, a document the map does not link, a broken link)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import knowledge_check as kc  # noqa: E402

HEAD = """@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix project: <https://example.org/morrow-glow/project#> .
project:Test a project:Test ; rdfs:label "suite" ; project:path "tests" .
project:ADR-0001 a project:Decision ; project:path "docs/adr/0001-first.md" .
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
        body = 'project:X a project:Service ; rdfs:label "x" ; project:state "implemented" ; project:implementedBy "src" ; project:testedBy project:Test ; project:decidedBy project:ADR-0001 .\n'
        self.assertEqual(self.run_check(body), [])

    def test_missing_path(self) -> None:
        body = 'project:X a project:Service ; rdfs:label "x" ; project:state "implemented" ; project:implementedBy "src/gone.rs" .\n'
        self.assertIn("no such file", "\n".join(self.run_check(body)))

    def test_path_outside_repository(self) -> None:
        body = 'project:X a project:Service ; rdfs:label "x" ; project:state "implemented" ; project:implementedBy "../etc" .\n'
        self.assertIn("inside the repository", "\n".join(self.run_check(body)))

    def test_undefined_and_wrongly_typed_references(self) -> None:
        body = 'project:X a project:Service ; rdfs:label "x" ; project:state "planned" ; project:testedBy project:Nothing ; project:decidedBy project:Test .\n'
        out = "\n".join(self.run_check(body))
        self.assertIn("project:Nothing: not defined", out)
        self.assertIn("expected Decision", out)

    def test_state_and_code_required(self) -> None:
        out = "\n".join(self.run_check('project:X a project:Screen ; rdfs:label "x" ; project:state "done" .\nproject:Y a project:Screen ; rdfs:label "y" ; project:state "partial" .\n'))
        self.assertIn("project:X: needs exactly one state", out)
        self.assertIn("project:Y: is partial but names no code", out)

    def test_unlisted_decision_record(self) -> None:
        (self.root / "docs" / "adr" / "0002-second.md").write_text("x")
        self.assertIn("0002-second.md: decision record not listed", "\n".join(self.run_check("")))

    def test_decision_path_must_match_its_number(self) -> None:
        out = self.run_check('project:ADR-0002 a project:Decision ; project:path "docs/adr/0001-first.md" .\n')
        self.assertIn("project:ADR-0002: needs one path", "\n".join(out))

    # -- interfaces (check 5 on commit; 6 and 7 with --repository) --------

    def write_interfaces(self, ids: list[str], routes: str = "") -> None:
        (self.root / "docs" / "architecture").mkdir(parents=True, exist_ok=True)
        rows = "".join(f"| [{i}](#{i.lower()}) | x |\n" for i in ids)
        sections = "".join(f"## {i}\n\n" for i in ids)
        (self.root / kc.INTERFACES).write_text(f"# Interfaces\n\n{rows}\n{routes}\n{sections}")

    def interface(self, name: str, spec: str | None = None) -> str:
        spec = spec or f"{kc.INTERFACES}#{name.lower()}"
        return f'project:{name} a project:Interface ; rdfs:label "x" ; project:state "implemented" ; project:specifiedIn "{spec}" .\n'

    def test_valid_interface_with_its_users(self) -> None:
        self.write_interfaces(["IF-A"])
        body = self.interface("IF-A") + 'project:X a project:Service ; rdfs:label "x" ; project:state "planned" ; project:consumes project:IF-A .\n'
        self.assertEqual(self.run_check(body), [])

    def test_interface_needs_label_state_and_specification(self) -> None:
        self.write_interfaces(["IF-A"])
        out = "\n".join(self.run_check("project:IF-A a project:Interface .\n"))
        self.assertIn("project:IF-A: has no rdfs:label", out)
        self.assertIn("project:IF-A: needs exactly one state", out)
        self.assertIn("project:IF-A: needs exactly one specifiedIn", out)

    def check_repository(self, body: str) -> list[str]:
        return kc.check_interfaces(self.root, kc.declared_interfaces(HEAD + body))

    def test_specification_file_on_commit_section_on_demand(self) -> None:
        self.write_interfaces(["IF-A"])
        body = self.interface("IF-A", f"{kc.INTERFACES}#gone")
        self.assertEqual(self.run_check(body), [], "a renamed heading does not stop a commit")
        out = "\n".join(self.check_repository(body))
        self.assertIn("no section #gone", out)
        self.assertIn("point it at a heading", out)
        gone = self.interface("IF-A", "docs/missing.md#if-a")
        self.assertIn("no such file", "\n".join(self.run_check(gone)))

    def test_interfaces_match_both_ways_with_fix_hints(self) -> None:
        self.write_interfaces(["IF-A", "IF-B"])
        body = self.interface("IF-A") + self.interface("IF-C", f"{kc.INTERFACES}#if-a")
        self.assertEqual(self.run_check(body), [], "not checked on commit")
        out = "\n".join(self.check_repository(body))
        self.assertIn("IF-B has no project:IF-B a project:Interface; add it to the interfaces section", out)
        self.assertIn("project:IF-C: not in the overview", out)
        self.assertIn("add a row | [IF-C](#section)", out)

    def test_consumes_points_to_an_interface(self) -> None:
        body = 'project:X a project:Service ; rdfs:label "x" ; project:state "planned" ; project:consumes project:Test .\n'
        self.assertIn("expected Interface", "\n".join(self.run_check(body)))

    def test_every_openapi_route_is_named(self) -> None:
        self.write_interfaces(["IF-A"], "`GET /api/v1/runs/{id}` and `GET /api/v1/runs/{id}/events`")
        spec = self.root / kc.OPENAPI
        spec.parent.mkdir(parents=True)
        spec.write_text('{"paths": {"/api/v1/runs/{id}": {}, "/api/v1/runs/{id}/events": {}, "/api/v1/runs/{id}/output": {}}}')
        self.assertEqual(self.run_check(self.interface("IF-A")), [], "not checked on commit")
        out = self.check_repository(self.interface("IF-A"))
        self.assertEqual(len(out), 1, out)
        self.assertIn(f"route /api/v1/runs/{{id}}/output of {kc.OPENAPI} is not named; write it in full", out[0])

    # -- the map (check 8, with --repository) ----------------------------

    def write_map(self, text: str) -> None:
        (self.root / kc.MAP).write_text(text)

    def test_map_links_every_document(self) -> None:
        (self.root / "README.md").write_text("# Read me\n")
        (self.root / "docs" / "guide.md").write_text("# Guide\n")
        self.write_map("[readme](../README.md), [decisions](adr/)\n")
        docs = ["README.md", "docs/guide.md", "docs/adr/0001-first.md", "docs/progress/2026-01-01-x.md", "a/fixtures/b.md"]
        out = kc.check_map(self.root, docs)
        self.assertEqual(len(out), 1, out)
        self.assertIn(f"docs/guide.md: document not linked from the map {kc.MAP}; add [guide.md](guide.md) to its row under 'By kind'", out[0])

    def test_broken_links_and_sections_are_reported(self) -> None:
        (self.root / "docs" / "guide.md").write_text("# Guide\n\n## Web UI: `apps/web` (Rust + React)\n")
        self.write_map("[a](gone.md) [b](guide.md#nowhere) [c](guide.md#web-ui-appsweb-rust--react) [d](https://example.org) [e](#by-kind)\n")
        out = "\n".join(kc.check_map(self.root, []))
        self.assertIn("link gone.md: no such file or directory; fix the link or the heading", out)
        self.assertIn("link guide.md#nowhere: no section #nowhere", out)
        self.assertIn("no section #by-kind", out)
        self.assertNotIn("web-ui", out)
        self.assertNotIn("example.org", out)

    def test_handbook_lists_every_page_and_links_resolve(self) -> None:
        book = self.root / kc.HANDBOOKS[0]
        book.mkdir(parents=True)
        (book / "SUMMARY.md").write_text("- [A](a.md)\n")
        (book / "a.md").write_text("# A\n\n[gone](gone.md) [out](../../../../README.md)\n")
        (self.root / "README.md").write_text("# Read me\n")
        (book / "b.md").write_text("# B\n")
        pages = [kc.HANDBOOKS[0] + name for name in ("SUMMARY.md", "a.md", "b.md")]
        out = kc.check_handbook(self.root, pages)
        self.assertEqual(len(out), 3, out)
        self.assertIn("a.md: link gone.md", out[0])
        self.assertIn("a.md: link ../../../../README.md: outside the book", out[1])
        self.assertIn(f"b.md: not listed in {kc.HANDBOOKS[0]}SUMMARY.md", out[2])
        self.assertEqual(kc.check_handbook(self.root, []), [])

    def test_handbook_has_the_same_pages_in_every_language(self) -> None:
        for book in kc.HANDBOOKS:
            (self.root / book).mkdir(parents=True)
            (self.root / book / "SUMMARY.md").write_text("- [A](a.md)\n")
            (self.root / book / "a.md").write_text("# A\n\n![p](../../images/p.png)\n")
        (self.root / kc.HANDBOOK_PICTURES).mkdir(parents=True)
        (self.root / kc.HANDBOOK_PICTURES / "p.png").write_bytes(b"")
        pages = [book + name for book in kc.HANDBOOKS for name in ("SUMMARY.md", "a.md")]
        self.assertEqual(kc.check_handbook(self.root, pages), [])
        self.assertEqual(kc.check_handbook(self.root, [p for p in pages if p != kc.HANDBOOKS[1] + "a.md"]),
                         [f"{kc.HANDBOOKS[1]}a.md: missing; another language has this page"])

    def test_shipped_map_and_interfaces_pass(self) -> None:
        self.assertEqual(kc.check_map(kc.ROOT, kc.tracked_documents(kc.ROOT)), [])
        text = kc.DEFAULT_FILE.read_text(encoding="utf-8")
        self.assertEqual(kc.check_interfaces(kc.ROOT, kc.declared_interfaces(text)), [])

    def test_commit_check_ignores_the_map(self) -> None:
        self.write_map("[a](gone.md)\n")
        (self.root / "docs" / "new.md").write_text("# New, not in the map\n")
        self.assertEqual(self.run_check(""), [], "the commit check reads only the vocabulary")

    def test_unsupported_syntax_is_an_error(self) -> None:
        with self.assertRaises(kc.ParseError):
            kc.parse(HEAD + "project:X project:y [ project:z 1 ] .\n")


if __name__ == "__main__":
    unittest.main()
