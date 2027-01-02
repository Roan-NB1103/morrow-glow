"""Unit tests of scripts/dbt_docs.py (standard library only), with a small
program in the place of dbt. That the real dbt writes the site in this form is
tested in the running stack (deployments/compose/tests/control-plane.sh)."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("dbt_docs", SCRIPTS / "dbt_docs.py")
assert spec is not None and spec.loader is not None
dbt_docs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dbt_docs)
sys.path.remove(str(SCRIPTS))

SETTINGS = 'window.__DBT_DOCS__ = {"duckdb_cdn_base":"CDN","telemetry":{"enabled":false}};'
INDEX = f"<head><script>{SETTINGS}</script><script type=\"module\" src=\"./assets/a.js\"></script></head>"
# Writes INDEX, with the address that it was given, to --output-dir.
DBT = f"""#!{sys.executable}
import pathlib, sys
option = dict(zip(sys.argv[3::2], sys.argv[4::2]))
if pathlib.Path("broken").exists():
    sys.exit("error: a model does not compile")
site = pathlib.Path(option["--output-dir"])
site.mkdir()
(site / "index.html").write_text({INDEX!r}.replace("CDN", option["--duckdb-cdn-base"]))
"""


class Docs(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project, self.runs = self.root / "project", self.root / "runs"
        self.project.mkdir()
        self.runs.mkdir()
        self.site = self.runs / "docs"
        self.dbt = self.root / "dbt"
        self.dbt.write_text(DBT)
        self.dbt.chmod(0o700)

    def generate(self) -> None:
        dbt_docs.generate(str(self.dbt), self.project, self.site)

    def test_the_settings_move_to_a_file(self) -> None:
        self.generate()
        html = (self.site / "index.html").read_text()
        self.assertNotIn("__DBT_DOCS__", html)
        self.assertIn('<script src="./config.js"></script><script type="module"', html)
        self.assertEqual((self.site / "config.js").read_text().strip(), SETTINGS.replace("CDN", dbt_docs.DUCKDB))

    def test_a_new_site_replaces_the_old_one_whole(self) -> None:
        self.generate()
        (self.site / "left-over").write_text("x")
        self.generate()
        self.assertEqual(sorted(p.name for p in self.site.iterdir()), ["config.js", "index.html"])
        self.assertEqual([p.name for p in self.runs.iterdir()], ["docs"])

    def test_a_failure_keeps_the_old_site_and_says_why(self) -> None:
        self.generate()
        (self.project / "broken").touch()
        with self.assertRaisesRegex(dbt_docs.DocsError, "does not compile"):
            self.generate()
        self.assertTrue((self.site / "index.html").is_file())

    def test_another_form_of_the_page_is_refused(self) -> None:
        self.dbt.write_text(DBT.replace("__DBT_DOCS__", "__OTHER__"))
        with self.assertRaisesRegex(dbt_docs.DocsError, "0 settings scripts"):
            self.generate()
        self.assertFalse(self.site.exists())

    def test_a_site_set_aside_by_a_stopped_replacement_comes_back(self) -> None:
        self.generate()
        self.site.rename(self.runs / "docs.old")
        dbt_docs.restore(self.site)
        self.assertEqual([p.name for p in self.runs.iterdir()], ["docs"])
        dbt_docs.restore(self.site)
        self.assertTrue(self.site.exists())

    def test_a_failure_is_tried_again_later_and_less_often(self) -> None:
        first = dbt_docs.RETRY_SECONDS
        watch = dbt_docs.Watch(None)
        self.assertTrue(watch.due("a", 0))
        watch.tried("a", 0, False)
        self.assertFalse(watch.due("a", first - 1))
        self.assertTrue(watch.due("b", 1), "a change does not wait")
        self.assertTrue(watch.due("a", first))
        watch.tried("a", first, False)
        self.assertFalse(watch.due("a", 3 * first - 1))
        self.assertTrue(watch.due("a", 3 * first))
        watch.tried("a", 3 * first, True)
        self.assertFalse(watch.due("a", 10**6))

    def test_what_makes_a_new_site(self) -> None:
        def state() -> object:
            return dbt_docs.state(self.project, self.runs)

        first = state()
        self.generate()
        self.assertEqual(state(), first, "its own files do not count")
        run = self.runs / "mg_retail-0000001-abcdef1"
        run.mkdir()
        self.assertEqual(state(), first, "a run that goes on")
        (run / "run_results.json").write_text("{}")
        ended = state()
        self.assertNotEqual(ended, first)
        custom = self.project / "models" / "custom" / "gold"
        custom.mkdir(parents=True)
        (custom / "mine.sql").write_text("select 1")
        saved = state()
        self.assertNotEqual(saved, ended)
        (custom / "mine.sql").unlink()
        self.assertNotEqual(state(), saved)


if __name__ == "__main__":
    unittest.main()
