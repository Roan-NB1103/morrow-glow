# 2026-12-11 — ADR-0011: authentication delegated to an external identity provider (D007)

- **PR:** [#29](https://github.com/Roan-NB1103/morrow-glow/pull/29) (draft), branch `claude/m1-auth-oidc-adr`, from `main` (independent of the other open PRs).
- **Origin:** founder review of 2026-12-11 with usability and business trials in mind. Holding on to a closed environment means sign-in does not delegate security where it belongs. The founder asked for an ADR draft for D007. Founder decision in the same message: OIDC sign-in need not be on `main` in v0.1.0, and is a must requirement for v1.0.0. Not a roadmap deliverable; done during M1 (approved). Documentation and a throwaway spike; no product code.

## Acceptance test

1. A Proposed ADR records the founder's decision exactly: v0.1.0 has Local mode only; Team mode with OIDC sign-in is a must for v1.0.0. Everything else is marked as a proposal.
2. The ADR splits responsibility between the identity provider and the control plane. It covers the protocol, token validation, who may sign in, identity key, roles, sessions, exposure rule, non-browser clients and audit. It has a validation plan of negative tests.
3. Standards the ADR relies on are verified or marked "to verify". Nothing is claimed as implemented.
4. The roadmap v1.0 row and the threat model's D007 section point to the decision and the ADR. `AGENTS.md` is not changed (founder-only).
5. `pre-commit run --all-files` passes.

## Result

| File | Change |
|---|---|
| `docs/adr/0011-authentication-delegation.md` | New, Proposed: Local and Team modes, release requirements (founder decision), design of Team mode, optional interim step behind Cloudflare Access (spending decision first), upstream verification, consequences, validation plan, replacement path |
| `ROADMAP_16_WEEKS.md` | v1.0 candidate: must-have Team mode with OIDC sign-in (ADR-0011). W10: the local auth boundary leaves room for OIDC |
| `docs/security/threat-model.md` | D007 section: founder decision of 2026-12-11 and a link to ADR-0011; D007 stays open in `AGENTS.md` |
| `spikes/w10-oidc-mock/` | Mock identity provider spike (see below) |
| `docs/dependencies/inventory.toml` | Candidate entry for the OIDC client library |

## Mock identity provider spike (added on 2026-12-11, founder request)

The founder asked for whatever can be tested now with mocks. [`spikes/w10-oidc-mock`](../../spikes/w10-oidc-mock/README.md) runs the ADR-0011 validation items that need no control plane. It uses an in-process mock provider and the candidate library `openidconnect` 4.1.0. The library is evaluated, not chosen.

- `spikes/w10-oidc-mock/run.sh`: `cargo fmt --check`, `clippy -D warnings`, then 34 tests. All pass in about 1 s once built.
- **Mutation check.** Each product check and each relevant library setting was removed in a throwaway copy, one at a time: 16 mutations, and each made at least one test fail.
- **Findings for the product:**
  - The library accepts any `iat` by default, so the product bounds it.
  - The library leaves the JWKS refresh, the `state` check, RFC 9207 `iss`, nonce single use, the tenant allowlist and the identity key to the application.
  - `allow_any_alg()` would accept HS256 keyed with the client secret.
- **Dependency.** `rsa` 0.9.10 is affected by RUSTSEC-2023-0071, a timing leak of the private key. A relying party that only verifies signatures holds no RSA private key, so it is not affected. It needs an exception or a newer release before W10.
- **ADR-0011 updated:** token validation, the upstream verification table, and the status of the validation plan.
- **Inventory:** candidate entry `openidconnect (OIDC client library)`, concern Human auth, tier Optional. `tools/license_watch.py` reports 28 entries and 0 failures.

## Evidence

- RFC 9700 (OAuth 2.0 Security Best Current Practice, BCP 240, January 2025): https://www.rfc-editor.org/info/rfc9700/. Search excerpt read on 2026-12-11.
- MCP authorization specification: https://modelcontextprotocol.io/specification/2025-06-18/basic/authorization. Search excerpt read on 2026-12-11. It is based on OAuth 2.1 and uses protected resource metadata (RFC 9728), authorization server metadata (RFC 8414) and resource indicators (RFC 8707).
- Not re-read in this session; marked "to verify" in the ADR:
  - OIDC Core and RFC 7636, 8628 and 9207;
  - provider claims (Google `hd`, Entra ID `tid`);
  - the Cloudflare Access assertion;
  - a Rust OIDC library.
- `pre-commit run --all-files`: all six hooks passed; `python3 tools/domains.py check`: 0 problems.

## Limitations

- Design only. Nothing in this PR signs anyone in, and no claim of OIDC support is made in public text.
- The founder's decision covers OIDC sign-in for v1.0.0. TLS, roles, audit and the validation plan as the release check are proposed with it and need the founder's confirmation when the ADR is accepted.
- A central deployment needs hosting, which costs money, and business data in a trial brings privacy obligations. Both are the founder's decisions and stay outside this repository.

## Waiting on the founder

1. Review this PR. Accepting ADR-0011 accepts the proposed parts too, or say which parts to change.
2. Record D007 in `AGENTS.md` (founder-only). Suggested text: "D007: Auth — DECIDED 2026-12-11: v0.1.0 Local mode only (loopback, per-install secret); Team mode with sign-in through an external identity provider (OIDC) is a must for v1.0.0 (ADR-0011)."
3. Later, only if a business trial comes before W10: the interim step behind Cloudflare Access needs a spending decision and the company's identity provider.
