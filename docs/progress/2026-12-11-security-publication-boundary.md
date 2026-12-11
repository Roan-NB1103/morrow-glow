# 2026-12-11 — What the public repository does not publish (`SECURITY.md`)

- **PR:** [#27](https://github.com/Roan-NB1103/morrow-glow/pull/27) (draft), branch `claude/m1-security-publication-boundary`, from `main` (12aae6e). Independent of #26.
- **Origin:** founder request of 2026-12-11. The founder asked for the agent's security view on putting design information in the public repository, then asked for a `SECURITY.md` addition, reviewed from an attacker's point of view. Not a roadmap deliverable.

## Acceptance test

1. `SECURITY.md` says what is published and why: the design is public on purpose, and security rests on the controls.
2. It lists what is never published, and in which channels:
   - unfixed vulnerabilities, including through a public fix;
   - unpublished upstream findings;
   - working exploits;
   - running-environment details;
   - credentials and where they are kept;
   - open weaknesses of a running environment;
   - personal and business data.
3. It says what to do when something is published by mistake.
4. The threat model points to it: TM-A4 (private context leaking) and TM-G3 (name squatting).
5. `pre-commit run --all-files` passes.

## Attacker's view

An attacker reads everything public. For each kind of public information: what it gives an attacker, how the project responds, and what this PR changes.

| Public information | What it gives an attacker | Response | Change in this PR |
|---|---|---|---|
| Pinned versions and digests (`compose.yaml`, inventory) | Matching against new CVEs | Inherent to open source. The defence is updating fast: the inventory and Dependabot. | None; version pins stay public |
| Architecture, ADRs, threat model, diagrams | A map of components and trust boundaries | The controls do not depend on secrecy. Hiding the design would also hide it from reviewers. | Stated in `SECURITY.md` |
| Known limitations and spike checks | A recipe, if written as one | Document impact and mitigation, not step-by-step exploitation | Item 3: no working exploits for unfixed issues |
| Security fixes in public PRs | The vulnerability, before users can update | Fixes for unfixed issues go through the private advisory's fork | Item 1 covers the fix and the commit message too |
| CI logs, artifacts, screenshots and posts | Tokens, internal URLs and environment details shown by mistake | Same rules as for files | Channels listed explicitly |
| Planned names (`morrow-glow`, `morrow-glow.pages.dev`, package and image names) | A name to register first, then serve look-alike content or packages, including a fake preview sign-in | Register before committing a real value | "Names" paragraph; TM-G3 updated |
| Edited or deleted text | Earlier versions stay in GitHub's edit history, forks and caches | Rotate first; delete rather than edit | "Published by mistake" steps |
| `AGENTS.md`, `.claude/settings.json`, scheduled-run times | How and when the agents act, and the gaps in the deny rules | The deny rules are a second line of defence only. The primary controls are the App permissions, the `main` ruleset and the trust rule (TM-A1, A2, A8, A9). The files must be in the repository for cloud sessions to load them. | None |

## Evidence

```text
$ pre-commit run --all-files
gitleaks / actionlint / zizmor / dependency inventory / domains / domains-selftest: Passed
```

The CommonMark render (markdown-it-py 3.0.0) of the new section: 20 list items in the expected structure.

## Review pass (later on 2026-12-11)

TM-G3 still called the merged #13 a "draft PR". Corrected here, because this PR changes that row; #26 corrects the other references of this kind. CI's gitleaks job was checked: it scans the full history, as item 5 of the new section says.

## Limitations

- These are rules, not checks. gitleaks catches credential patterns only; the other items depend on review.
- `SECURITY.md` and the threat model are CODEOWNERS files. The founder decides on the wording.

## Waiting on the founder

- Review and accept this PR into `main`.
- TM-G3 (founder actions):
  - register the Cloudflare Pages project name;
  - decide D001, and reserve the domain and package names before they are committed as real values.
