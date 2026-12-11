# ADR-0011: Authentication delegated to an external identity provider (D007)

- Status: Proposed. Founder decision of 2026-12-11, recorded here: sign-in through an external identity provider (OIDC) for a central team deployment is a **must requirement for v1.0.0** and is **not required for v0.1.0**. The rest of this record is a proposal.
- Date: 2026-12-11
- Deciders: founder
- Related: D007 (authentication, open in `AGENTS.md`); threat model "D007: authentication approach", TM-C3, TM-C8, TM-C9, TM-E1–E6; ADR-0001 (control plane is the only policy enforcement point); ADR-0004 (preview behind Cloudflare Access); ADR-0010 (backup and restore, proposed in #28); roadmap W10 "auth boundary/local-demo mode", v0.2.x "external OIDC", v1.0 "secure auth"

## Context

The founder reviewed the design on 2026-12-11 with usability and business trials in mind. The finding: holding on to a closed environment means that sign-in does not delegate security where it belongs.

The design as it stands:

- The threat model recommends L2 for the Playground: a generated per-install secret, loopback only.
- It recommends E1 for exposed profiles: OIDC against an external identity provider.
- v0.1.0 supports L2 only.
- Decided constraint: demo auth refuses non-loopback bindings.
- `GRAND_DESIGN.md` §3 lists the Developer profile as "OIDC when exposed". The roadmap puts "external OIDC" in v0.2.x and "secure auth" in v1.0.

With local auth only, a business trial lacks:

- sign-in with company accounts (Google Workspace, Microsoft Entra ID, Okta, …);
- the identity provider's controls: multi-factor authentication, conditional access, account suspension when someone leaves, sign-in monitoring;
- an audit trail per person;
- data in one managed place instead of on each user's device (TM-C8, TM-C9).

The identity provider already does these well. Rebuilding them in the project would add a password store and account recovery, which the threat model rejects (E2).

## Decision

Sign-in is delegated to the organization's identity provider through OpenID Connect. The project stores no passwords; authorization, sessions and audit stay in the control plane. There are two modes: Local (loopback, single user, for learning; v0.1.0) and Team (a central deployment that requires OIDC; must for v1.0.0).

### Release requirements (founder decision, 2026-12-11)

| Release | Authentication |
|---|---|
| v0.1.0 | Local mode only: the loopback Playground with per-install secret auth (L2 in the threat model). Team mode is not required and not claimed. Proposed: the W10 auth boundary is built so that OIDC plugs in later without changing the API's authorization model. |
| v1.0.0 | **Must (founder decision):** Team mode, in which people sign in through an external identity provider (OIDC). Proposed with it, for the founder to confirm when accepting this record: TLS, role-based authorization and per-person audit as designed below, and the validation plan below as the release check. Backup of the central state is proposed separately (ADR-0010, in #28). |

### Proposed design of Team mode

1. **Division of responsibility.**
   - The identity provider owns authentication: credentials, multi-factor authentication, device and conditional-access policy, account lifecycle.
   - The control plane owns authorization (roles), sessions and audit.
   - The project stores no passwords.
2. **Protocol.**
   - OpenID Connect, authorization code flow with PKCE, with the control plane as a confidential client.
   - `state` and `nonce` are required. The `iss` parameter is checked in the authorization response (RFC 9207). Redirect URIs match exactly.
   - No implicit flow, and no tokens in browser storage.
   - Follows RFC 9700 (OAuth 2.0 Security Best Current Practice).
3. **Token validation.** Signature through the provider's JWKS, with key rotation. `iss`, `aud`, `exp`, `iat` and `nonce` are checked. Clock skew is bounded.
4. **Who may sign in.** Deny by default. The configuration lists the allowed issuers and the tenant or domain:
   - Entra ID: the `tid` claim;
   - Google Workspace: the `hd` claim, together with `email_verified`.

   Optionally, it also lists allowed groups or users.
5. **Identity key.** A user is `(issuer, subject)`, never the email address, because email addresses change and get reused.
6. **Authorization.**
   - Roles in the control plane: viewer, editor, approver, admin. They are assigned in the control plane or mapped from identity-provider groups.
   - The first administrator is named in the configuration by `(issuer, subject)`, not by "first to sign in".
   - Every API and MCP call is authorized (TM-E1–E6).
7. **Sessions.**
   - The session is kept on the server and carried in a cookie that is `HttpOnly`, `Secure` and `SameSite=Lax`. Lax rather than Strict, because the identity provider's redirect back to the site is a cross-site navigation.
   - A new session ID is issued at sign-in. Idle and absolute timeouts apply.
   - Changes require CSRF protection.
   - Sign-out ends the session, and ends it at the identity provider where it supports that.
8. **Exposure rule.** This replaces "demo auth refuses non-loopback bindings":
   - a binding other than loopback is allowed only when OIDC and TLS are configured;
   - the control plane and `doctor` refuse it otherwise;
   - demo auth still refuses any binding other than loopback.

   Only the control plane is exposed. Upstream consoles (Dagster webserver, RustFS console) never are.
9. **Non-browser clients.**
   - CLI: the OAuth device authorization grant (RFC 8628), or a loopback redirect with PKCE.
   - Remote MCP: the MCP authorization specification (OAuth 2.1 based, with protected resource metadata RFC 9728 and resource indicators RFC 8707). The specification version is pinned at W11.
   - Services authenticate with workload identity, never with user tokens.
10. **Audit.** The audit log records each of these with `(issuer, subject)`, time and source:
    - sign-in and failed sign-in;
    - role changes;
    - administrative actions;
    - data access through the API and MCP.

### Optional interim step (only with a spending decision)

For a business trial before the control plane exists (W10), a trial deployment may sit behind an identity-aware proxy: Cloudflare Access with the company's identity provider, as for the preview in ADR-0004.

- The application verifies the proxy's signed assertion: the Cloudflare Access JWT, its signature and its audience.
- It never trusts an identity header on its own (threat model E3).
- This is a stopgap. It does not satisfy the v1.0.0 requirement, because authorization and audit still belong in the control plane.

## Upstream verification

| Item | Value | Evidence (command, URL, date) |
|---|---|---|
| OAuth security practice | RFC 9700 (BCP 240), January 2025 | https://www.rfc-editor.org/info/rfc9700/ (search excerpt, 2026-12-11) |
| MCP authorization | OAuth 2.1 based, with RFC 9728 and RFC 8707; versions 2025-06-18 and later | https://modelcontextprotocol.io/specification/2025-06-18/basic/authorization (search excerpt, 2026-12-11); version to pin at W11 |
| OIDC Core 1.0, RFC 7636 (PKCE), RFC 8628 (device grant), RFC 9207 (issuer identification) | Cited from the standards; not re-read in this session | To re-read when implementing |
| Provider claims for the allowlist (Google `hd` and `email_verified`, Entra ID `tid`) and logout support | From provider documentation as known to the agent; not re-read in this session | To verify per provider when implementing |
| Cloudflare Access signed assertion (interim step only) | Not re-read in this session | To verify if the interim step is chosen |
| Rust OIDC client library | Not chosen. Candidates must be verified for version, licence, maintenance and audit history before use (`AGENTS.md` rule 2) | To verify at implementation |
| Identity providers for tests | At least one in CI (a local test provider) and two real ones before v1.0.0 (for example Google Workspace and Entra ID) | To decide; real tenants need the founder (accounts, possibly cost) |

## Consequences

Positive:

- Authentication strength, MFA and offboarding come from the company's identity provider. The project holds no passwords.
- Business trials sign in with company accounts, and every action is attributable to a person.
- Central state can be backed up and managed in one place, which addresses TM-C8 and TM-C9 for business data.

Negative, and what becomes harder:

- An internet-facing deployment widens the attack surface. It needs TLS, sound session handling, rate limiting, timely patching and monitoring. The DuckDB query sandbox (TM-D1) matters more once queries come from the network.
- Someone has to operate the central deployment: updates, backups, incident response. Hosting costs money; the founder decides.
- Business data in a trial brings privacy and contractual obligations. They are handled outside this repository.
- Identity-provider differences: claims, group formats, logout support. These need per-provider tests.

## Validation plan

v1.0.0 must pass all of these in CI against a test identity provider, and manually against two real ones:

- A token with the wrong `iss` or `aud`, an expired token, a replayed `nonce` and a mismatched `state` are each rejected.
- Mix-up: an authorization response whose `iss` does not match is rejected.
- A user from another tenant or domain is refused. An unverified email is refused for Google.
- Changing a user's email address keeps their identity and roles. A new user who gets a reused address gets none of them.
- Session fixation fails. Sign-out ends access. The idle and absolute timeouts take effect.
- A state change without a CSRF token is refused.
- Each role reaches only its endpoints, for the API and for MCP.
- A binding other than loopback is refused without OIDC and TLS, and accepted with them. Demo auth still refuses any binding other than loopback.
- Audit entries exist for sign-in, failed sign-in, role change and data access.

For v0.1.0: the W10 tests of local mode (TM-C3: foreign `Origin`, DNS rebinding), and an interface test showing that an OIDC implementation can be added behind the same authorization calls.

## Replacement path

OIDC is a standard, so any compliant identity provider works, including a self-hosted one such as Keycloak. The control plane depends on an authentication interface in `crates/security-core`, not on a provider, so the OIDC library or the provider can change without touching authorization.
