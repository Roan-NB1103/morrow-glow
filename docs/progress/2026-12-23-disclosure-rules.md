# 2026-12-23: disclosure rules for public text (`AGENTS.md`)

- **What:** `AGENTS.md` operating contract item 14: design intent and evidence stay public; unfixed vulnerability details go into a private GitHub security advisory draft until the fix; facts about a running deployment never appear in public text.
- **Why:** the founder asked whether the detailed design intent and evidence in public PRs give attackers material. Established open-source practice publishes designs and threat models (security must not rest on a secret design; the code is public anyway); what helps attackers is unfixed vulnerability details and the location of running systems. Founder decision 2026-12-23 in the agent session.
- **Follow-up:** the agent checks the open PRs and `docs/` against the rule once this merges and reports anything found privately.
- **PR:** see the pull request that adds this file.
