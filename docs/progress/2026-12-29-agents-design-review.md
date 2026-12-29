# 2026-12-29: design review at every PR and milestone (AGENTS.md 3.8)

- PR: (link added after opening)
- Summary: the founder asked, in the agent session, that every PR (before implementing and before opening) and the start and completion of every milestone be reviewed the way E2b part 2 was re-reviewed: "simple" judged across the whole architecture at each level (ecosystem, services, workflows, components, scripts), an independent reviewer asked to refute the agent's claims and to return supporting and refuting evidence with a support rate per claim, and the most reliable reconciled information taken as right rather than the agent's first view. Added as `AGENTS.md` 3.8, recorded with its date in `docs/decisions.md`, and as entries 4.3 to 4.5 of the development practices (English and Japanese).
- Evidence: the case that led to it: #148 first shipped a hand-written HTTP/1.1 parser while hyper's client was already a dependency (`crates/docker-gate/src/proxy.rs`); the critical review of #149, #150 and the E2b part 2 plan then found a missing network, a duplicated test set-up and four defects.
- Waits on the founder: review (`AGENTS.md` changes need it, `CODEOWNERS`).
