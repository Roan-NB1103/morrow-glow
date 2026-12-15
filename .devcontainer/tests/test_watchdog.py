"""Tests of the Codespaces watchdog's script (codespaces-watchdog.yml).

The script is taken from the workflow file itself and run with bash, with a
stand-in for `gh` that serves a fixture instead of the GitHub API and records
every stop request. Needs bash, jq and GNU date (as on GitHub's runners).
Run: python3 -m unittest discover -s .devcontainer/tests
"""

from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import subprocess
import tempfile
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
CANDIDATES = (
    ROOT / ".github" / "workflows" / "codespaces-watchdog.yml",
    ROOT / ".github" / "workflows-pending" / "codespaces-watchdog.yml",
)

# Stand-in for gh: `gh api repos/...` prints the fixture; `gh api -X POST
# user/codespaces/NAME/stop` records NAME and fails if FAKE_GH_STOP_FAILS is set.
FAKE_GH = """#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_GH_CALLS"], "a") as calls:
    calls.write(" ".join(args) + "\\n")
if args[:3] == ["api", "-X", "POST"] and args[3].endswith("/stop"):
    sys.exit(1 if os.environ.get("FAKE_GH_STOP_FAILS") else 0)
if args[:1] == ["api"] and args[1].startswith("repos/"):
    sys.stdout.write(open(os.environ["FAKE_GH_FIXTURE"]).read())
    sys.exit(0)
sys.exit(2)
"""


def workflow_script() -> str:
    """The `run:` block of the watchdog step, as bash will see it."""
    path = next(p for p in CANDIDATES if p.exists())
    lines = path.read_text().splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "run: |") + 1
    indent = len(lines[start]) - len(lines[start].lstrip())
    block = []
    for line in lines[start:]:
        if line.strip() and len(line) - len(line.lstrip()) < indent:
            break
        block.append(line)
    return textwrap.dedent("\n".join(block)) + "\n"


def ago(minutes: int) -> str:
    t = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=minutes)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def codespace(name, state, started, ref="claude/m2-example"):
    return {
        "name": name,
        "state": state,
        "last_used_at": started,
        "git_status": {"ref": ref},
        "machine": {"name": "basicLinux32gb"},
        "idle_timeout_minutes": 30,
        "retention_expires_at": None,
    }


class WatchdogTest(unittest.TestCase):
    def run_watchdog(self, fixture, token="dummy-token", stop_fails=False):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            (tmp / "bin").mkdir()
            gh = tmp / "bin" / "gh"
            gh.write_text(FAKE_GH)
            gh.chmod(0o755)
            (tmp / "fixture.json").write_text(json.dumps(fixture))
            (tmp / "calls").write_text("")
            (tmp / "summary.md").write_text("")
            env = {
                "PATH": f"{tmp / 'bin'}:{os.environ['PATH']}",
                "GH_TOKEN": token,
                "REPO": "owner/repo",
                "MAX_UPTIME_MINUTES": "180",
                "GITHUB_STEP_SUMMARY": str(tmp / "summary.md"),
                "FAKE_GH_FIXTURE": str(tmp / "fixture.json"),
                "FAKE_GH_CALLS": str(tmp / "calls"),
            }
            if stop_fails:
                env["FAKE_GH_STOP_FAILS"] = "1"
            proc = subprocess.run(
                ["bash", "-c", workflow_script()],
                env=env, capture_output=True, text=True, timeout=60,
            )
            calls = (tmp / "calls").read_text().splitlines()
            summary = (tmp / "summary.md").read_text()
        stops = [c.split()[3] for c in calls if c.startswith("api -X POST")]
        return proc, stops, summary

    def test_stops_only_codespaces_running_past_the_limit(self):
        fixture = {"total_count": 4, "codespaces": [
            codespace("long", "Available", ago(240)),
            codespace("recent", "Available", ago(60)),
            codespace("stopped-earlier", "Shutdown", ago(600)),
            codespace("never-started", "Available", None),
        ]}
        proc, stops, summary = self.run_watchdog(fixture)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(stops, ["user/codespaces/long/stop"])
        self.assertIn("Codespaces: 4. Stopped now: 1.", summary)
        self.assertRegex(summary, r"\| long \| claude/m2-example \| Available \| .* \| 24\d \| 30 \| - \| stopped \|")
        self.assertRegex(summary, r"\| recent \| .* \| \d+ \| 30 \| - \| - \|")
        self.assertIn("| stopped-earlier | claude/m2-example | Shutdown |", summary)
        self.assertIn("| never-started | claude/m2-example | Available | basicLinux32gb | - | - |", summary)
        self.assertIn("::warning title=Codespace stopped::long on claude/m2-example", proc.stdout)
        self.assertIn("watchdog: codespaces=4 stopped=1", proc.stdout)

    def test_no_codespaces(self):
        proc, stops, summary = self.run_watchdog({"total_count": 0, "codespaces": []})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(stops, [])
        self.assertIn("Codespaces: 0. Stopped now: 0.", summary)

    def test_more_than_one_page_fails_without_stopping(self):
        fixture = {"total_count": 101, "codespaces": [codespace("long", "Available", ago(240))]}
        proc, stops, _ = self.run_watchdog(fixture)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(stops, [])

    def test_missing_token_fails_before_any_call(self):
        proc, stops, _ = self.run_watchdog({"total_count": 0, "codespaces": []}, token="")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("CODESPACES_WATCHDOG_TOKEN is not set", proc.stdout)
        self.assertEqual(stops, [])

    def test_failed_stop_fails_the_run(self):
        fixture = {"total_count": 1, "codespaces": [codespace("long", "Available", ago(240))]}
        proc, stops, _ = self.run_watchdog(fixture, stop_fails=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(stops, ["user/codespaces/long/stop"])

    def test_unexpected_response_fails(self):
        proc, stops, _ = self.run_watchdog({"message": "Bad credentials"})
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(stops, [])


if __name__ == "__main__":
    unittest.main()
