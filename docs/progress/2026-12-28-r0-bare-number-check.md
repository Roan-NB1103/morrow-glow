# R0: bare numbers fail pre-commit (ADR-0022 step d)

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/138, on `claude/r0-bare-number-check`.
- Summary: after #135 to #137 no bare number is left, so pre-commit now runs `tools/magic_numbers.py check` (hook `bare-numbers`) on every commit, over all files. A failure prints each finding as `file:line: value: line` and one line on how to fix it (a name, a comment on the line, or an allow-list entry with its reason). AGENTS.md section 5 says that pre-commit checks the rule. Two new tests of `check`.
- Evidence (measured 2026-12-28): a full scan takes 0.29 s; with `sleep 30` appended to `deployments/compose/scripts/health.sh` and staged, `pre-commit run bare-numbers` failed with exit 1 and named `health.sh:69: 30`; with the line removed it passed; tool tests 28 passed; the whole pre-commit run passed.
- Waits on the founder: review (it also changes AGENTS.md, a CODEOWNERS file). R0 is complete with it.
