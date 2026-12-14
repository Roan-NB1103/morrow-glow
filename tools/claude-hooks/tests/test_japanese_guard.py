"""Tests for tools/claude-hooks: the Japanese-output guard and its installer.

Both scripts run as subprocesses, as Claude Code runs them. The guard runs
from a temporary copy so that its log is written outside the repository; the
installer writes into a temporary CLAUDE_CONFIG_DIR.

  python -m unittest discover -s tools/claude-hooks/tests
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
GUARD = HERE / "japanese-guard.py"
INSTALL = HERE / "install.py"

USER = {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "続けて"}]}}
TOOL_RESULT = {"type": "user", "message": {"role": "user",
                                           "content": [{"type": "tool_result", "content": "ok"}]}}
SYSTEM_TEXT = {"type": "user", "message": {"role": "user",
                                           "content": [{"type": "text", "text": "<system-reminder>x"}]}}


def said(text: str) -> dict:
    return {"type": "assistant", "message": {"role": "assistant",
                                             "content": [{"type": "text", "text": text}]}}


JA = said("テストを実行します。`cargo test` の結果を確認します。")
EN = said("Now I am running the integration test and checking the results.")


class GuardTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.guard = self.tmp / "japanese-guard.py"
        shutil.copy(GUARD, self.guard)
        self.transcript = self.tmp / "transcript.jsonl"

    def run_guard(self, event: str, records: list[dict] | None = None, **fields) -> str:
        if records is not None:
            self.transcript.write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
        payload = {"hook_event_name": event, "transcript_path": str(self.transcript), **fields}
        done = subprocess.run([sys.executable, "-I", str(self.guard)], input=json.dumps(payload),
                              capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def log_lines(self) -> list[list[str]]:
        log = self.tmp / "japanese-guard.log"
        return [line.split("\t") for line in log.read_text(encoding="utf-8").splitlines()]

    def test_post_tool_use_reminds_after_japanese(self) -> None:
        out = json.loads(self.run_guard("PostToolUse", [USER, EN, TOOL_RESULT, JA]))
        context = out["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        self.assertIn("日本語", context)
        self.assertNotIn("直前に", context)
        self.assertEqual(self.log_lines()[-1][1:], ["PostToolUse", "plain", "0"])

    def test_post_tool_use_strong_after_english(self) -> None:
        out = json.loads(self.run_guard("PostToolUse", [USER, JA, TOOL_RESULT, EN]))
        context = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("直前にユーザーへ見せた文が英語でした", context)
        self.assertIn("Now I am running", context)
        self.assertEqual(self.log_lines()[-1][1:], ["PostToolUse", "strong", "0"])

    def test_post_tool_use_without_transcript(self) -> None:
        self.transcript = self.tmp / "missing.jsonl"
        out = json.loads(self.run_guard("PostToolUse"))
        self.assertNotIn("直前に", out["hookSpecificOutput"]["additionalContext"])

    def test_stop_blocks_english_in_turn(self) -> None:
        out = json.loads(self.run_guard("Stop", [USER, JA, TOOL_RESULT, EN, TOOL_RESULT, JA],
                                        stop_hook_active=False, last_assistant_message="完了しました。"))
        self.assertEqual(out["decision"], "block")
        self.assertIn("1 件が英語", out["reason"])
        self.assertEqual(self.log_lines()[-1][1:], ["Stop", "block", "1"])

    def test_stop_blocks_english_final_message_only(self) -> None:
        self.transcript = self.tmp / "missing.jsonl"
        out = json.loads(self.run_guard("Stop", last_assistant_message=EN["message"]["content"][0]["text"]))
        self.assertEqual(out["decision"], "block")

    def test_stop_passes_japanese_turn(self) -> None:
        self.assertEqual(self.run_guard("Stop", [USER, JA, TOOL_RESULT, JA],
                                        last_assistant_message="完了しました。"), "")
        self.assertEqual(self.log_lines()[-1][1:], ["Stop", "pass", "0"])

    def test_stop_ignores_english_before_last_user_message(self) -> None:
        self.assertEqual(self.run_guard("Stop", [EN, USER, JA], last_assistant_message="完了"), "")

    def test_system_text_does_not_start_a_turn(self) -> None:
        out = self.run_guard("Stop", [USER, EN, SYSTEM_TEXT, JA], last_assistant_message="完了")
        self.assertEqual(json.loads(out)["decision"], "block")

    def test_stop_lets_claude_stop_when_already_continuing(self) -> None:
        self.assertEqual(self.run_guard("Stop", [USER, EN], stop_hook_active=True), "")
        self.assertEqual(self.log_lines()[-1][1:], ["Stop", "skip-active", "0"])

    def test_code_urls_and_paths_do_not_count(self) -> None:
        text = ("確認しました。\n```sh\ndocker compose --profile dagster down --volumes --remove-orphans\n```\n"
                "結果は deployments/compose/scripts/reset.sh と https://example.com/very/long/english/path に"
                "あります。`python -m unittest discover -s tools/claude-hooks/tests` も通りました。")
        self.assertEqual(self.run_guard("Stop", [USER, said(text)], last_assistant_message="完了"), "")

    def test_short_english_fragments_do_not_count(self) -> None:
        self.assertEqual(self.run_guard("Stop", [USER, said("OK, PR #49")], last_assistant_message="完了"), "")

    def test_bad_input_is_ignored(self) -> None:
        for raw in ("not json", "[]", "{}"):
            done = subprocess.run([sys.executable, "-I", str(self.guard)], input=raw,
                                  capture_output=True, text=True, timeout=30, check=False)
            self.assertEqual((done.returncode, done.stdout), (0, ""), raw)

    def test_log_holds_no_message_text(self) -> None:
        self.run_guard("PostToolUse", [USER, EN])
        self.run_guard("Stop", [USER, EN], last_assistant_message="完了")
        log = (self.tmp / "japanese-guard.log").read_text(encoding="utf-8")
        self.assertNotIn("integration", log)
        self.assertTrue(all(len(line) == 4 for line in self.log_lines()))


class InstallTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.config)
        self.settings = self.config / "settings.json"

    def install(self) -> subprocess.CompletedProcess:
        env = {**os.environ, "CLAUDE_CONFIG_DIR": str(self.config)}
        return subprocess.run([sys.executable, "-I", str(INSTALL)], env=env,
                              capture_output=True, text=True, timeout=30, check=False)

    def guard_entries(self, settings: dict, event: str) -> list[dict]:
        return [h for e in settings["hooks"][event] for h in e["hooks"]
                if h["command"].endswith("japanese-guard.py")]

    def test_fresh_install_and_rerun(self) -> None:
        self.settings.write_text(json.dumps({"agentPushNotifEnabled": True,
                                             "hooks": {"Stop": [{"hooks": [{"type": "command",
                                                                            "command": "other"}]}]}}))
        os.chmod(self.settings, 0o600)
        first = self.install()
        self.assertEqual(first.returncode, 0, first.stderr)
        after_first = self.settings.read_text()
        second = self.install()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("already has the guard", second.stdout)
        self.assertEqual(self.settings.read_text(), after_first)

        settings = json.loads(after_first)
        self.assertTrue(settings["agentPushNotifEnabled"])
        self.assertEqual(settings["language"], "japanese")
        self.assertEqual(len(self.guard_entries(settings, "PostToolUse")), 1)
        self.assertEqual(len(self.guard_entries(settings, "Stop")), 1)
        self.assertEqual(settings["hooks"]["Stop"][0]["hooks"][0]["command"], "other")
        self.assertEqual(settings["hooks"]["PostToolUse"][0]["matcher"], "*")
        self.assertEqual(self.settings.stat().st_mode & 0o777, 0o600)

        copy = self.config / "hooks" / "japanese-guard.py"
        self.assertEqual(copy.read_bytes(), GUARD.read_bytes())
        self.assertTrue(os.access(copy, os.X_OK))
        command = self.guard_entries(settings, "Stop")[0]["command"]
        self.assertTrue(command.startswith("python3 -I ") and str(copy) in command)

    def test_install_without_settings_file(self) -> None:
        done = self.install()
        self.assertEqual(done.returncode, 0, done.stderr)
        settings = json.loads(self.settings.read_text())
        self.assertEqual(settings["language"], "japanese")
        self.assertEqual(len(self.guard_entries(settings, "PostToolUse")), 1)

    def test_existing_language_is_kept(self) -> None:
        self.settings.write_text(json.dumps({"language": "english"}))
        done = self.install()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(self.settings.read_text())["language"], "english")
        self.assertIn("kept existing", done.stdout)

    def test_broken_settings_change_nothing(self) -> None:
        for content in ("{not json", "[]", '{"hooks": []}', '{"hooks": {"Stop": {}}}'):
            self.settings.write_text(content)
            done = self.install()
            self.assertEqual(done.returncode, 1, content)
            self.assertEqual(self.settings.read_text(), content)
            self.assertFalse((self.config / "hooks" / "japanese-guard.py").exists(), content)


if __name__ == "__main__":
    unittest.main()
