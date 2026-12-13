#!/usr/bin/env python3
"""Japanese-output guard for Claude Code hooks (PostToolUse and Stop).

The founder reads agent sessions in Japanese. Agent replies drifted into
English during long runs, mostly in the short progress lines written right
after a tool result. This hook makes that visible and corrects it:

PostToolUse: after every tool call, add a one-line reminder to Claude's
context. If the text Claude showed just before the call was mostly
non-Japanese, add a stronger reminder that asks for a Japanese restatement.

Stop: if any text Claude showed in the current turn (since the user's last
typed message) is mostly non-Japanese, block the stop once and ask for a
Japanese restatement. When Claude Code is already continuing because of a
stop hook (stop_hook_active), let it stop.

A text counts as non-Japanese when, after removing code blocks, inline code,
URLs and path-like tokens, it has at least MIN_LETTERS letters and fewer than
MIN_JA_RATIO of them are Japanese. Only the tail of the transcript is read.

Each call appends one line (time, event, result, count) to
japanese-guard.log next to this script; no message text is stored. The log
is rotated once it passes LOG_MAX bytes.

Installed by tools/claude-hooks/install.py. Standard library only; exits 0
on any input so that a broken hook never stops a session.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time

TAIL_BYTES = 4 * 1024 * 1024
POST_TOOL_TAIL_BYTES = 1024 * 1024
MIN_LETTERS = 15
MIN_JA_RATIO = 0.15
QUOTE_CHARS = 80
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "japanese-guard.log")
LOG_MAX = 512 * 1024

CODE = re.compile(r"```.*?```", re.S)
INLINE = re.compile(r"`[^`]*`")
URL = re.compile(r"https?://\S+")
PATHLIKE = re.compile(r"\S*[/\\]\S*|\S+\.(?:md|sh|py|rs|toml|ya?ml|json|sql|txt)\b")
JA = re.compile(r"[぀-ヿ㐀-鿿ｦ-ﾟ]")
LATIN = re.compile(r"[A-Za-z]")

REMINDER = "進捗文も含め、ユーザーに見える文はすべて日本語で書く（コード・パス・固有名詞はそのまま）。"


def is_english(text: str) -> bool:
    t = PATHLIKE.sub(" ", URL.sub(" ", INLINE.sub(" ", CODE.sub(" ", text))))
    ja = len(JA.findall(t))
    latin = len(LATIN.findall(t))
    return ja + latin >= MIN_LETTERS and ja / (ja + latin) < MIN_JA_RATIO


def typed_user(record: dict) -> bool:
    """True for a message the user typed (not a tool result or system text)."""
    if record.get("type") != "user" or record.get("isMeta") or record.get("isCompactSummary"):
        return False
    content = (record.get("message") or {}).get("content")
    if isinstance(content, str):
        return not content.lstrip().startswith("<")
    if isinstance(content, list):
        parts = [x for x in content if isinstance(x, dict)]
        if any(x.get("type") == "tool_result" for x in parts):
            return False
        text = "".join(x.get("text", "") for x in parts if x.get("type") == "text")
        return bool(text.strip()) and not text.lstrip().startswith("<")
    return False


def turn_texts(path: str, tail: int = TAIL_BYTES) -> list[str]:
    """Texts Claude showed since the user's last typed message."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - tail))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    texts: list[str] = []
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict):
            continue
        if typed_user(record):
            texts = []
        elif record.get("type") == "assistant":
            for part in (record.get("message") or {}).get("content") or []:
                if isinstance(part, dict) and part.get("type") == "text":
                    texts.append(part.get("text", ""))
    return texts


def quote(text: str) -> str:
    return " ".join(text.split())[:QUOTE_CHARS]


def log(event: str, result: str, count: int = 0) -> None:
    try:
        if os.path.exists(LOG) and os.path.getsize(LOG) > LOG_MAX:
            os.replace(LOG, LOG + ".old")
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{stamp}\t{event}\t{result}\t{count}\n")
    except OSError:
        pass


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(data, dict):
        return 0
    event = data.get("hook_event_name")
    transcript = data.get("transcript_path") or ""
    if event == "PostToolUse":
        texts = turn_texts(transcript, POST_TOOL_TAIL_BYTES)
        strong = bool(texts) and is_english(texts[-1])
        log(event, "strong" if strong else "plain")
        message = REMINDER
        if strong:
            message = (
                f"直前にユーザーへ見せた文が英語でした（「{quote(texts[-1])}」）。"
                "次の文はその内容を日本語で言い直すこと。" + REMINDER
            )
        output = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": message}}
        print(json.dumps(output, ensure_ascii=False))
    elif event == "Stop" and data.get("stop_hook_active"):
        log(event, "skip-active")
    elif event == "Stop":
        texts = turn_texts(transcript)
        texts.append(data.get("last_assistant_message") or "")
        english = [t for t in texts if is_english(t)]
        log(event, "block" if english else "pass", len(english))
        if english:
            reason = (
                f"このターンでユーザーに見せた文のうち {len(english)} 件が英語でした"
                f"（最初の1件: 「{quote(english[0])}」）。"
                "英語で伝えた内容を日本語で簡潔に言い直してから終えること。" + REMINDER
            )
            print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
