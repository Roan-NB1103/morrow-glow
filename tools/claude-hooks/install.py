#!/usr/bin/env python3
"""Install the Japanese-output guard into the user's Claude Code settings.

  python3 -I tools/claude-hooks/install.py

Copies japanese-guard.py to <config>/hooks/ and adds to <config>/settings.json:

  * "language": "japanese" (Claude Code's documented response-language
    setting), unless "language" is already set to something else;
  * a PostToolUse hook (every tool) and a Stop hook that run the copy.

<config> is $CLAUDE_CONFIG_DIR, or ~/.claude. Other settings are kept, and a
second run changes nothing. This is user-level configuration, not the
repository's .claude/settings.json: the founder's cloud environment runs it
from its setup script (see README.md).

Exit codes: 0 installed or already installed, 1 settings.json could not be
read as a JSON object (nothing changed). Standard library only.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
import tempfile
from pathlib import Path

SCRIPT_NAME = "japanese-guard.py"
# Indentation of the written settings file, as Claude Code writes it.
JSON_INDENT = 2
LANGUAGE = "japanese"
TIMEOUT_SECONDS = 10
EVENTS = ("PostToolUse", "Stop")


def config_dir() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env) if env else Path.home() / ".claude"


def write_atomic(path: Path, data: bytes, mode: int) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def has_guard(entries: object) -> bool:
    if not isinstance(entries, list):
        return False
    for entry in entries:
        for hook in (entry or {}).get("hooks", []) if isinstance(entry, dict) else []:
            if isinstance(hook, dict) and str(hook.get("command", "")).endswith(SCRIPT_NAME):
                return True
    return False


def main() -> int:
    config = config_dir()
    settings_path = config / "settings.json"
    settings: dict = {}
    if settings_path.exists():
        try:
            settings = json.loads(settings_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"install: cannot read {settings_path}: {exc}; nothing changed", file=sys.stderr)
            return 1
        if not isinstance(settings, dict):
            print(f"install: {settings_path} is not a JSON object; nothing changed", file=sys.stderr)
            return 1
    hooks = settings.get("hooks", {})
    if not isinstance(hooks, dict):
        print(f"install: \"hooks\" in {settings_path} is not an object; nothing changed", file=sys.stderr)
        return 1
    for event in EVENTS:
        if hooks.get(event) is not None and not isinstance(hooks[event], list):
            print(f"install: hooks.{event} in {settings_path} is not a list; nothing changed",
                  file=sys.stderr)
            return 1

    source = Path(__file__).resolve().parent / SCRIPT_NAME
    target = config / "hooks" / SCRIPT_NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    script = source.read_bytes()
    if not target.exists() or target.read_bytes() != script:
        write_atomic(target, script, 0o755)
        print(f"install: copied {SCRIPT_NAME} to {target}")

    changed = False
    language = settings.get("language")
    if language is None:
        settings["language"] = LANGUAGE
        changed = True
    elif language != LANGUAGE:
        print(f"install: kept existing \"language\": {language!r}")

    command = {"type": "command", "command": f"python3 -I {shlex.quote(str(target))}",
               "timeout": TIMEOUT_SECONDS}
    for event, entry in (("PostToolUse", {"matcher": "*", "hooks": [command]}),
                         ("Stop", {"hooks": [command]})):
        entries = hooks.get(event)
        if not has_guard(entries):
            hooks[event] = (entries or []) + [entry]
            changed = True
    if changed:
        settings["hooks"] = hooks
        text = json.dumps(settings, ensure_ascii=False, indent=JSON_INDENT) + "\n"
        mode = settings_path.stat().st_mode & 0o777 if settings_path.exists() else 0o644
        write_atomic(settings_path, text.encode("utf-8"), mode)
        print(f"install: updated {settings_path}")
    else:
        print(f"install: {settings_path} already has the guard")
    return 0


if __name__ == "__main__":
    sys.exit(main())
