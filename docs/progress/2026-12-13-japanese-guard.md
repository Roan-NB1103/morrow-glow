# Japanese-output guard for agent sessions

- Date: 2026-12-13
- PR: [#56](https://github.com/Roan-NB1103/morrow-glow/pull/56) (draft), branch `claude/tooling-japanese-guard`, from `main` (independent)
- Scope: requested by the founder in chat on 2026-12-13 (report the cause of the agent's repeated English replies and put a reliable control in place; the founder chose this route). Agent tooling, not a roadmap deliverable; no product code changes.

## Acceptance test

1. Claude Code's `language` setting is `japanese` in the user-level settings of the agent's cloud container.
2. After every tool call, a reminder reaches the agent's context; after a mostly English chat text it is a stronger one that quotes the text.
3. A turn in which the agent showed a mostly English chat text does not end before the agent is asked to restate it in Japanese; a turn without one ends normally, and a stop hook never blocks twice in a row.
4. The installer keeps other settings, is idempotent, and changes nothing when `settings.json` is not a JSON object.
5. Japanese texts with code, paths and URLs are not judged English.

## Cause found (agent session transcript, from the first request for Japanese on 2026-12-11)

- 553 chat texts of 15 letters or more: about 300 in English.
- 288 of those were written right after a tool result. The 17 replies written directly after a user message were all in Japanese.
- Once English, the output stayed English: about 90 texts in a row on 2026-12-13 06:50–07:25 UTC.
- Contributing: tool output and repository files are in English; the conversation summary after context compaction is in English; no setting or check enforced the language (the `language` setting was unset); the scheduled-run prompt asks only for the final report in Japanese.

## Result

- Applied to this container's user settings on 2026-12-13 (founder's approval in chat): from the next tool call, the `language` instruction and the hook reminder appeared in the agent's context; the hook log shows `PostToolUse plain` after each call and `Stop pass` at the end of the turn (12:06:53 UTC).
- `python -m unittest discover -s tools/claude-hooks/tests`: **17 tests, all passed**. With the guard disabled (`MIN_JA_RATIO = 0.0` in a copy), 4 tests fail.
- On all 820 chat texts of the session, no text written in Japanese was judged English; the one judged English that contains Japanese is an English sentence quoting a Japanese message.
- The lines proposed for the cloud environment's setup script, run from the directory above the checkout: first run copied the script and found the settings already in place; second run changed nothing. With an empty `HOME` (a new container), the installer created `settings.json` with the language and one entry for each hook.
- Run time per call: 0.04–0.07 s on a 90 MB transcript (only the tail is read).

## What changed

- `tools/claude-hooks/japanese-guard.py`: the `PostToolUse` and `Stop` hook (standard library only).
- `tools/claude-hooks/install.py`: copies the hook to `~/.claude/hooks/` (or `$CLAUDE_CONFIG_DIR/hooks/`) and adds `language` and both hooks to the user-level `settings.json`.
- `tools/claude-hooks/README.md`, `tools/claude-hooks/tests/test_japanese_guard.py`.
- `.pre-commit-config.yaml`: `claude-hooks-tests` runs the tests when a file in `tools/claude-hooks/` changes.
- `.github/CODEOWNERS`: `/tools/claude-hooks/` (the code runs in the agent's harness at container start).
- The repository's `.claude/` is unchanged.

## Security and privacy

- The hook reads only the local transcript and writes only its log, which holds time, event, result and a count, no message text. No network access, no new dependency.
- The installer writes only under the user's Claude Code configuration directory.
- The setup script runs the installer from the repository checkout, as it already runs `pre-commit install-hooks` from it.

## Waiting on the founder

1. Review and merge this PR.

Done: the founder approved the cloud environment's setup-script change on 2026-12-13. It adds, after the existing steps:

```sh
# Japanese-output guard for the agent's chat (tools/claude-hooks/README.md)
if [ -f morrow-glow/tools/claude-hooks/install.py ]; then
  python3 -I morrow-glow/tools/claude-hooks/install.py || echo "japanese-guard: install failed" >&2
fi
```

The whole script was run from the directory above the checkout before it was saved: every step passed, and with a broken `settings.json` the installer printed the warning and the script went on (exit 0). The lines are skipped when the checkout has no `tools/claude-hooks/install.py`, so they do nothing until this PR is merged. The setup script runs only when a container is built fresh; that run has not happened yet.

## Known limitations

- A chat text already shown cannot be taken back; the guard corrects it in the same turn.
- The reminder adds a few dozen tokens per tool call.
- Local Claude Code sessions on the founder's own computer are not covered unless the installer is run there.
