# Spike: Team mode sign-in against a mock identity provider (ADR-0011)

[ADR-0011](../../docs/adr/0011-authentication-delegation.md) (Accepted on 2026-12-11) delegates sign-in to an external identity provider through OpenID Connect. This spike runs the parts of its validation plan that need no control plane, against an in-process mock provider. It answers two questions:

- Which checks does the candidate library `openidconnect` 4.1.0 enforce by itself?
- Which must the product add?

This is a throwaway experiment, not product code. It does not choose the library, and the product's sign-in is not built (v1.0.0, ADR-0011).

Results are from 2026-12-11, Rust 1.97.0, linux/amd64. All 34 tests pass in about 1 s once the crate is built.

```sh
spikes/w10-oidc-mock/run.sh
```

It needs the pinned Rust toolchain and, for the first build, access to crates.io. The crate has its own `Cargo.lock` and an empty `[workspace]` table, so it is not part of the repository workspace.

## What it does

- **`src/mock_idp.rs`, a mock OpenID provider.**
  - It serves discovery, JWKS and the token endpoint through the library's own HTTP client interface. It stands in for the browser round trip to the authorization endpoint.
  - It behaves like a strict provider:
    - code flow only;
    - exact redirect URI;
    - PKCE with S256;
    - client authentication with `client_secret_basic`;
    - single-use codes;
    - `iss` in the authorization response (RFC 9207).
  - On request it misbehaves:
    - wrong `iss`, wrong or extra `aud`;
    - expired token, or `iat` in the future;
    - wrong or missing nonce;
    - `alg: none`, or HS256 keyed with the client secret;
    - a foreign key, a spoofed `kid`, or a flipped signature bit;
    - key rotation;
    - another `iss` in the discovery document or in the authorization response.
  - RSA keys are generated at run time and never written to disk.
- **`src/team_login.rs`, a reference relying party.**
  - It uses the library for:
    - the authorization request with PKCE and nonce;
    - the code exchange;
    - ID token validation.
  - It adds the checks that ADR-0011 puts on the product:
    - a single-use login transaction bound to the browser, with a lifetime;
    - the `state` comparison;
    - the RFC 9207 `iss` check;
    - a bound on `iat`;
    - one JWKS refresh for an unknown key;
    - the tenant allowlist (Entra ID `tid`; Google Workspace `hd` with `email_verified`; deny by default);
    - identity as `(iss, sub)`;
    - the bootstrap administrator named by `(iss, sub)`;
    - roles.
- **`tests/adr0011.rs`:** one test per case below.

## Results

### Enforced by the library with its defaults

| Case | Result |
|---|---|
| `iss` claim of another issuer | Rejected (`InvalidIssuer`) |
| `aud` without this client, or with an additional untrusted audience | Rejected (`InvalidAudience`) |
| Expired token | Rejected (`Expired`) |
| Nonce of another login, or no nonce | Rejected (`InvalidNonce`) |
| Unsigned token (`alg: none`) | Rejected (`NoSignature`) |
| HS256 keyed with the client secret | Rejected (`DisallowedAlg`): only RS256 is allowed by default |
| Flipped signature bit; foreign key under the provider's `kid` | Rejected (`CryptoError`) |
| Discovery document naming another issuer | Rejected at discovery |

### Library defaults the product must tighten

| Case | Finding |
|---|---|
| `iat` one hour in the future | **Accepted by the library's default verifier.** The product sets an `iat` check (2 minutes skew, 10 minutes maximum age in the spike); then it is rejected. |
| Unknown signing key | The library reports `NoMatchingKey` and leaves refreshing to the application. The product refreshes the JWKS once: a rotated key is then accepted, and a foreign key is still rejected. In this flow ID tokens arrive only over the back channel from the token endpoint, but the product should still limit how often it refreshes. |
| Nonce replay | The library only compares the nonce. Replay protection comes from the product's single-use login transaction. |
| `azp` | Not checked by the library (see the comment in `verification/mod.rs`). Not needed while `aud` holds only this client, which the library enforces. |

### Enforced by the product (`team_login.rs`)

| Case | Result |
|---|---|
| Forged `state` | Rejected (`StateMismatch`) |
| Login CSRF: attacker's callback link opened by the victim | Rejected (`StateMismatch`) |
| Callback replayed, or opened in another browser | Rejected (`UnknownLogin`) |
| Login older than its lifetime (10 minutes) | Rejected (`LoginExpired`) |
| Mix-up: another `iss` in the authorization response (RFC 9207) | Rejected (`IssuerMismatch`) |
| No `iss` although the provider supports it | Rejected (`IssuerMissing`) |
| Provider returns `access_denied` | Rejected (`ProviderError`) |
| Victim's authorization code injected into the attacker's login | Rejected by the provider's PKCE check (`invalid_grant`) |
| User of another tenant; allowed `tid` asserted by another issuer | Rejected (`TenantNotAllowed`) |
| Google account of another domain, or without `hd` | Rejected (`TenantNotAllowed`) |
| Google account of the allowed domain with `email_verified` false | Rejected (`EmailNotVerified`) |
| Empty allowlist | Nobody signs in |
| Allowed user without a granted role | Signs in with no role |
| Email address changed at the provider | Same identity, roles kept, email updated |
| Email address reused by a new person (new `sub`) | No roles of the previous holder |

### Do the tests catch a missing check?

The checks were removed one at a time, each in a throwaway copy of the crate, and the tests were run again. 16 mutations were tried, and each made at least one test fail:

- **Product checks (11):**
  - the `state` comparison;
  - the RFC 9207 mismatch check, and the missing-`iss` check;
  - the tenant allowlist;
  - the `iat` bound;
  - the JWKS refresh;
  - the provider's PKCE check;
  - single use of the transaction;
  - its lifetime;
  - `email_verified`;
  - identity keyed by email instead of `sub`.
- **Library settings (5):**
  - `allow_any_alg()`;
  - `insecure_disable_signature_check()`;
  - `require_audience_match(false)`;
  - `require_issuer_match(false)`;
  - no nonce check.

With `allow_any_alg()`, a token signed with HS256 using the client secret is accepted. The product must keep the default (RS256 only) or allow only the asymmetric algorithms the provider announces, and never call the four library settings above.

## The candidate library

| Item | Value | Evidence |
|---|---|---|
| Crate | `openidconnect` 4.1.0, released 2026-10-31, MIT | crates.io API, 2026-12-11 |
| HTTP | Default features pull in `reqwest`; the spike turns them off. The product needs an HTTP client that does not follow redirects (SSRF; the library's own example says so) | `Cargo.toml`; the crate's `examples/gitlab.rs` |
| Licenses of the build graph | 199 packages across all target platforms. All are under permissive licenses: MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause, Unicode-3.0, Zlib, or Unlicense OR MIT. `r-efi` also offers LGPL-2.1-or-later, alongside MIT and Apache-2.0 | `cargo metadata --locked` |
| Advisories | No advisory page for `openidconnect` or `oauth2` on rustsec.org. `rsa` 0.9.10, a dependency, is affected by [RUSTSEC-2023-0071](https://rustsec.org/advisories/RUSTSEC-2023-0071.html) (Marvin attack: timing leak of the **private** key; fixed in `rsa` 0.10.0, released 2026-11-08) | rustsec.org, 2026-12-11 |

On RUSTSEC-2023-0071: a relying party that only verifies RS256 signatures holds no RSA private key, so the leak does not apply to it. `cargo-deny` would still flag the crate. Before W10, either the advisory gets a documented exception with this reason, or a release of `openidconnect` on `rsa` 0.10 is used. If client authentication ever uses `private_key_jwt`, the product does not use RSA keys through `rsa` 0.9.

## Not covered here

These items need the control plane (W10, W11) or real providers:

- session cookie attributes and session fixation;
- CSRF on state-changing requests;
- role enforcement per API and MCP endpoint;
- audit entries;
- refusal of a binding other than loopback without OIDC and TLS;
- sign-out;
- the device grant for the CLI;
- MCP authorization.

The mock encodes the agent's reading of the specifications. ADR-0011 still requires tests against two real identity providers before v1.0.0.
