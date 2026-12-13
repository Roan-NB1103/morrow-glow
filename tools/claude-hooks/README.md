# Claude Code hooks for the founder's agent sessions

`japanese-guard.py` keeps the agent's chat output in Japanese, the language the founder reads agent sessions in. It is user-level configuration for the founder's own cloud environment. The repository's `.claude/settings.json` does not use it, so it does not change the language of anyone else's Claude Code session.

## What it does

| Part | When it runs | What it does |
|---|---|---|
| `"language": "japanese"` | Every request | Claude Code's documented [`language` setting](https://code.claude.com/docs/en/settings-reference#language): Claude Code passes it to Claude as an instruction to respond in Japanese. |
| `PostToolUse` hook | After every tool call | Adds a one-line reminder to Claude's context. If the text shown just before the call was mostly non-Japanese, the reminder quotes it and asks for a Japanese restatement. |
| `Stop` hook | When Claude is about to end its turn | If any text shown in the turn (since the user's last typed message) was mostly non-Japanese, blocks the stop once (`"decision": "block"`) and asks for a Japanese restatement. When Claude Code is already continuing because of a stop hook (`stop_hook_active`), it lets Claude stop. |

Why after tool calls: in the agent session that led to this tool, 288 of the 304 English chat texts were written right after a tool result; none of the replies written directly after a user message were in English.

A text counts as non-Japanese when, after code blocks, inline code, URLs and path-like tokens are removed, at least 15 letters remain and fewer than 15 % of them are Japanese. On the 820 chat texts of that session, no text written in Japanese was judged non-Japanese.

Limits:

- A text already on screen cannot be taken back. The hooks make sure the next text after a tool call is reminded, and that the turn does not end before an English text is restated in Japanese.
- Files the agent writes into the repository (ADRs, PR bodies, commit messages) stay in English by repository convention; the hooks look only at chat text.
- The `PostToolUse` reminder adds a few dozen tokens per tool call.

## Install

```sh
python3 -I tools/claude-hooks/install.py
```

The installer copies `japanese-guard.py` to `~/.claude/hooks/` (or `$CLAUDE_CONFIG_DIR/hooks/`) and adds the `language` setting and both hooks to `~/.claude/settings.json`. Other settings stay as they are; an existing `language` value is kept. A second run changes nothing. If `settings.json` cannot be read as a JSON object, the installer exits 1 and changes nothing.

Claude Code reloads `settings.json` while a session runs, so the hooks apply from the next tool call. A cloud container loses this configuration when it is replaced. To give each new container the guard, add these lines to the cloud environment's setup script (environment settings, not this repository); the script starts in the directory that holds the repository checkout. A failing setup script stops the session from starting, so an installer failure only prints a warning:

```sh
if [ -f morrow-glow/tools/claude-hooks/install.py ]; then
  python3 -I morrow-glow/tools/claude-hooks/install.py || echo "japanese-guard: install failed" >&2
fi
```

## Check that it runs

- Claude Code's `/hooks` menu lists the configured hooks and where each one comes from (here: user settings).
- Each call appends one line to `~/.claude/hooks/japanese-guard.log`: time, event, result (`plain`, `strong`, `pass`, `block` or `skip-active`) and a count. No message text is stored. The log is rotated at 512 KiB.

## Remove

Delete the two hook entries and the `language` line from `~/.claude/settings.json`, then delete `~/.claude/hooks/japanese-guard.py` and its log. In the cloud environment, also remove the installer lines from the setup script.

## Tests

```sh
python -m unittest discover -s tools/claude-hooks/tests
```

The tests run both scripts as subprocesses, as Claude Code does, against temporary transcripts and a temporary `CLAUDE_CONFIG_DIR`. Pre-commit runs them when a file in this directory changes.
