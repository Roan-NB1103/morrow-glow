"""Unit tests for tools/magic_numbers.py (ADR-0022)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "magic_numbers", Path(__file__).resolve().parent.parent / "magic_numbers.py"
)
magic_numbers = importlib.util.module_from_spec(SPEC)
sys.modules["magic_numbers"] = magic_numbers  # dataclasses look the module up
SPEC.loader.exec_module(magic_numbers)


def values(text: str, lang: str) -> list[str]:
    return [f.value for f in magic_numbers.scan_text("x", text, lang)]


class ReportsBareNumbers(unittest.TestCase):
    def test_constant_across_lines_is_a_definition(self):
        text = "LIMITS = (\n    (\"days\", 3, 366),\n)\nx = f(7)\n"
        self.assertEqual([f.value for f in magic_numbers.scan_text("a.py", text, "python")], ["7"])

    def test_python_text_across_lines_is_not_scanned(self):
        text = 'text = f"""\nSHA-256 of 42 files\n"""\nx = f(7)\n'
        self.assertEqual([f.value for f in magic_numbers.scan_text("a.py", text, "python")], ["7"])

    def test_number_explained_on_its_line(self):
        text = "a = f(400, 2000)  # days before the first batch\nb = g(400)\n"
        self.assertEqual([f.value for f in magic_numbers.scan_text("a.py", text, "python")], ["400"])
        rust = "let a = f(3); // retries\nlet b = f(3);\n"
        self.assertEqual([f.value for f in magic_numbers.scan_text("a.rs", rust, "rust")], ["3"])

    def test_typescript_named_attribute_or_property(self):
        text = (
            "<Bar barSize={18} margin={{ left: 8, right: 12 }} />\n"
            "w = on ? 2 : 3;\n"
            "f(x, 7);\n"
            "<span className={`size-2 max-w-64 ${dot}`} />\n"
        )
        found = [f.value for f in magic_numbers.scan_text("a.tsx", text, "typescript")]
        self.assertEqual(found, ["2", "3", "7"])
        # Only TypeScript: in Python a keyword argument is no such exception.
        self.assertEqual([f.value for f in magic_numbers.scan_text("a.py", "f(timeout=30)\n", "python")], ["30"])

    def test_compose_hyphenated_name_and_shell_rules(self):
        text = (
            "ARGS: --auth-host=scram-sha-256\n"
            "dir: fixtures/demo-2026-12-13\n"
            "cmd: umask 077 && sleep 5\n"
        )
        self.assertEqual([f.value for f in magic_numbers.scan_text("c.yaml", text, "compose")], ["5"])

    def test_test_scripts_are_skipped(self):
        for path in ("deployments/compose/scripts/smoke-test.sh", "demo/x/tests/integration.sh", "a_test.py"):
            self.assertIsNone(magic_numbers.language(path), path)
        self.assertEqual(magic_numbers.language("deployments/compose/scripts/health.sh"), "shell")

    def test_shell_argument_count_and_mkdir_mode(self):
        text = '[ $# -ge 2 ] || usage\nmkdir -p -m 700 /tmp/a\nsleep 2\n'
        self.assertEqual([f.value for f in magic_numbers.scan_text("a.sh", text, "shell")], ["2"])

    def test_image_tag_that_is_one_number(self):
        text = "image: redis:8\nservices: {a: {image: \"node:22@sha256:abc\"}}\nurl: http://localhost:8080\n"
        self.assertEqual([f.value for f in magic_numbers.scan_text("compose.yaml", text, "compose")], ["8080"])
        docker = "FROM node:22@sha256:abc AS build\nFROM --platform=linux/amd64 python:3 AS run\nEXPOSE 9000\n"
        self.assertEqual([f.value for f in magic_numbers.scan_text("Dockerfile", docker, "dockerfile")], ["9000"])

    def test_character_class_range(self):
        text = "case $v in *[!A-Za-z0-9]*) ;; esac\ngrep '^[0-9]$' f\ncase $s in *[!0-9]*) ;; esac\nsleep 3\n"
        self.assertEqual([f.value for f in magic_numbers.scan_text("a.sh", text, "shell")], ["3"])

    def test_digit_groups(self):
        self.assertEqual([f.value for f in magic_numbers.scan_text("a.py", "x = f(5_000)\n", "python")], ["5_000"])

    def test_rust_type_alias_is_a_definition(self):
        text = "type Pair = [u8; 2];\nfn f(x: [u8; 3]) {}\n"
        self.assertEqual([f.value for f in magic_numbers.scan_text("a.rs", text, "rust")], ["3"])

    def test_rust_test_module_is_not_scanned(self):
        text = "fn f() -> u32 { 7 }\n#[cfg(test)]\nmod tests {\n    const _: u32 = 9;\n    fn g() { h(42); }\n}\n"
        self.assertEqual([f.value for f in magic_numbers.scan_text("a.rs", text, "rust")], ["7"])

    def test_rust_string_across_lines_is_not_scanned(self):
        text = 'const Q: &str = "SELECT ?c\nWHERE { } LIMIT 2000";\nlet q = format!("a\n LIMIT 300\n"); f(5);\n'
        self.assertEqual([f.value for f in magic_numbers.scan_text("a.rs", text, "rust")], [])
        self.assertEqual([f.value for f in magic_numbers.scan_text("a.rs", 'let c = \'"\'; f(5);\n', "rust")], ["5"])

    def test_rust_literal(self) -> None:
        self.assertEqual(values("let timeout = Duration::from_secs(30);", "rust"), ["30"])

    def test_typescript_layout_number(self) -> None:
        self.assertEqual(values("simulation.tick(fresh ? 300 : 60);", "typescript"), ["300", "60"])

    def test_shell_default_port(self) -> None:
        self.assertEqual(values('port=${MG_SMOKE_S3_PORT:-19000}', "shell"), ["19000"])

    def test_compose_value(self) -> None:
        self.assertEqual(values("      retries: 3", "compose"), ["3"])


class IgnoresWhatIsNotAPolicy(unittest.TestCase):
    def test_zero_and_one(self) -> None:
        self.assertEqual(values("let a = x + 1 - 0;", "rust"), [])

    def test_named_constants(self) -> None:
        for text, lang in [
            ("const TIMEOUT_SECONDS: u64 = 30;", "rust"),
            ("export const NODE_RADIUS = 12;", "typescript"),
            ("MAX_ROWS = 500", "python"),
            ("readonly RETRIES=5", "shell"),
        ]:
            self.assertEqual(values(text, lang), [], text)

    def test_comments_and_docstrings(self) -> None:
        self.assertEqual(values("// wait 30 seconds", "rust"), [])
        self.assertEqual(values('"""Load 30 days.\n\nThen 40."""\nx = 2', "python"), ["2"])

    def test_strings_and_indexes_in_code(self) -> None:
        self.assertEqual(values('print("took 30 s"); y = w[i - 2] + w[3]', "python"), [])

    def test_versions_dates_and_digests(self) -> None:
        line = "image: rustfs:1.0.7@sha256:0123456789abcdef0123 # 2026-12-27"
        self.assertEqual(values(line, "compose"), [])

    def test_shell_syntax(self) -> None:
        self.assertEqual(values('cmd >/dev/null 2>&1 || exit 2; chmod 600 "$f"; echo "$2"', "shell"), [])

    def test_http_status(self) -> None:
        self.assertEqual(values('[ "$code" = 200 ]', "shell"), [])
        self.assertEqual(values("return Err(laravel::abort(404));", "rust"), [])


class Paths(unittest.TestCase):
    def test_tests_fixtures_and_docs_are_skipped(self) -> None:
        for path in ["demo/ingestion/tests/x.py", "docs/a.md", "apps/web/resources/js/samples/a.ts", "spikes/x/a.rs"]:
            self.assertIsNone(magic_numbers.language(path), path)

    def test_languages(self) -> None:
        self.assertEqual(magic_numbers.language("deployments/compose/compose.yaml"), "compose")
        self.assertEqual(magic_numbers.language("crates/control-plane/src/runs.rs"), "rust")

    def test_allow_list_entries_have_reasons(self) -> None:
        files, _ = magic_numbers.load_allow()
        self.assertIn("crates/connector-sdk/src/sha256.rs", files)



class CheckMode(unittest.TestCase):
    """`check`, as pre-commit runs it: exit 1 and a hint on a finding, 0 otherwise."""

    def run_check(self, findings):
        saved = magic_numbers.scan
        magic_numbers.scan = lambda root: findings
        err = io.StringIO()
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(err):
                code = magic_numbers.main(["magic_numbers.py", "check"])
        finally:
            magic_numbers.scan = saved
        return code, out.getvalue(), err.getvalue()

    def test_finding_fails_with_a_hint(self):
        code, out, err = self.run_check([magic_numbers.Finding("a.sh", 3, "30", "sleep 30")])
        self.assertEqual(code, 1)
        self.assertIn("a.sh:3: 30: sleep 30", out)
        self.assertIn("config/defaults.env", err)

    def test_no_finding_passes(self):
        code, _, err = self.run_check([])
        self.assertEqual(code, 0)
        self.assertNotIn("config/defaults.env", err)

if __name__ == "__main__":
    unittest.main()
