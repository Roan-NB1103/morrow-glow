//! Reference relying party with the product-side checks ADR-0011 proposes.
//!
//! The library does the protocol work: building the authorization request
//! with PKCE, the code exchange, and ID token validation (signature, `iss`,
//! `aud`, `exp`, nonce). This module adds what the library leaves to the
//! application:
//!
//! - a single-use login transaction bound to the browser, with a lifetime;
//! - the `state` comparison;
//! - the `iss` parameter of the authorization response (RFC 9207);
//! - a bound on `iat`;
//! - one JWKS refresh when the key is unknown;
//! - the tenant allowlist;
//! - the identity key `(iss, sub)`, roles and the bootstrap administrator.

use crate::{Clock, Http, TeamTokenResponse, TenantClaims};
use openidconnect::core::{
    CoreAuthDisplay, CoreAuthPrompt, CoreErrorResponseType, CoreGenderClaim, CoreJsonWebKey,
    CoreJweContentEncryptionAlgorithm, CoreProviderMetadata, CoreResponseType, CoreRevocableToken,
    CoreRevocationErrorResponse, CoreTokenIntrospectionResponse,
};
use openidconnect::{
    AuthenticationFlow, AuthorizationCode, ClaimsVerificationError, Client, ClientId, ClientSecret,
    CsrfToken, EndpointNotSet, EndpointSet, IdTokenVerifier, IssuerUrl, JsonWebKeySet,
    JsonWebKeySetUrl, Nonce, PkceCodeChallenge, PkceCodeVerifier, RedirectUrl, Scope,
    SignatureVerificationError, StandardErrorResponse, TokenResponse,
};
use sha2::{Digest, Sha256};
use std::collections::{BTreeSet, HashMap};
use url::Url;

type TeamClientBase<
    HasAuthUrl = EndpointNotSet,
    HasDeviceAuthUrl = EndpointNotSet,
    HasIntrospectionUrl = EndpointNotSet,
    HasRevocationUrl = EndpointNotSet,
    HasTokenUrl = EndpointNotSet,
    HasUserInfoUrl = EndpointNotSet,
> = Client<
    TenantClaims,
    CoreAuthDisplay,
    CoreGenderClaim,
    CoreJweContentEncryptionAlgorithm,
    CoreJsonWebKey,
    CoreAuthPrompt,
    StandardErrorResponse<CoreErrorResponseType>,
    TeamTokenResponse,
    CoreTokenIntrospectionResponse,
    CoreRevocableToken,
    CoreRevocationErrorResponse,
    HasAuthUrl,
    HasDeviceAuthUrl,
    HasIntrospectionUrl,
    HasRevocationUrl,
    HasTokenUrl,
    HasUserInfoUrl,
>;

/// Client with the authorization and token endpoints set.
type TeamClient =
    TeamClientBase<EndpointSet, EndpointNotSet, EndpointNotSet, EndpointNotSet, EndpointSet>;

/// Who may sign in. The list is empty by default, which admits nobody.
#[derive(Clone, Debug)]
pub enum TenantRule {
    /// Microsoft Entra ID: issuer and `tid`.
    EntraTenant { issuer: String, tid: String },
    /// Google Workspace: issuer and `hd`, with `email_verified` true.
    GoogleDomain { issuer: String, hd: String },
}

#[derive(Clone, Debug)]
pub struct TeamConfig {
    pub issuer: String,
    pub client_id: String,
    pub client_secret: String,
    pub redirect_uri: String,
    /// RFC 9207: the provider sends `iss` in authorization responses.
    pub require_authorization_response_iss: bool,
    pub allow: Vec<TenantRule>,
    /// `(iss, sub)` of the first administrator, named in configuration.
    pub bootstrap_admin: Option<(String, String)>,
    pub max_clock_skew: chrono::Duration,
    pub max_token_age: chrono::Duration,
    pub login_lifetime: chrono::Duration,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Role {
    Viewer,
    Editor,
    Approver,
    Admin,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SignedIn {
    pub issuer: String,
    pub subject: String,
    pub email: Option<String>,
    pub roles: BTreeSet<Role>,
}

#[derive(Debug, PartialEq)]
pub enum LoginError {
    /// No login transaction for this browser (never started, or already used).
    UnknownLogin,
    LoginExpired,
    StateMismatch,
    /// RFC 9207: the authorization response names another issuer.
    IssuerMismatch(String),
    /// RFC 9207: the provider supports `iss` but the response lacks it.
    IssuerMissing,
    ProviderError(String),
    MissingCode,
    /// The token request failed (for example `invalid_grant`), or its
    /// response could not be parsed.
    TokenExchange(String),
    NoIdToken,
    /// ID token rejected by the library or by the `iat` bound.
    IdToken(ClaimsVerificationError),
    TenantNotAllowed,
    EmailNotVerified,
}

struct PendingLogin {
    state: CsrfToken,
    nonce: Nonce,
    pkce_verifier: PkceCodeVerifier,
    started: chrono::DateTime<chrono::Utc>,
}

#[derive(Clone, Debug, Default)]
struct UserRecord {
    email: Option<String>,
    roles: BTreeSet<Role>,
}

pub struct TeamLogin {
    config: TeamConfig,
    http: Http,
    clock: Clock,
    client: TeamClient,
    jwks_uri: JsonWebKeySetUrl,
    jwks: JsonWebKeySet<CoreJsonWebKey>,
    /// Keyed by the pre-login session ID, which a real deployment keeps in an
    /// HttpOnly cookie.
    pending: HashMap<String, PendingLogin>,
    users: HashMap<(String, String), UserRecord>,
    pub jwks_refreshes: u32,
}

/// Compares secrets without an early exit on the first differing byte.
fn same_secret(a: &str, b: &str) -> bool {
    Sha256::digest(a.as_bytes()) == Sha256::digest(b.as_bytes())
}

impl TeamLogin {
    /// Discovers the provider and builds the client. Fails if the discovery
    /// document names another issuer.
    pub fn new(config: TeamConfig, http: Http, clock: Clock) -> Result<Self, String> {
        let issuer = IssuerUrl::new(config.issuer.clone()).map_err(|e| e.to_string())?;
        let metadata = CoreProviderMetadata::discover(&issuer, &http).map_err(|e| e.to_string())?;
        let token_uri = metadata
            .token_endpoint()
            .cloned()
            .ok_or("no token endpoint")?;
        let client = TeamClientBase::new(
            ClientId::new(config.client_id.clone()),
            issuer,
            metadata.jwks().clone(),
        )
        .set_client_secret(ClientSecret::new(config.client_secret.clone()))
        .set_auth_uri(metadata.authorization_endpoint().clone())
        .set_token_uri(token_uri)
        .set_redirect_uri(
            RedirectUrl::new(config.redirect_uri.clone()).map_err(|e| e.to_string())?,
        );
        Ok(Self {
            jwks_uri: metadata.jwks_uri().clone(),
            jwks: metadata.jwks().clone(),
            config,
            http,
            clock,
            client,
            pending: HashMap::new(),
            users: HashMap::new(),
            jwks_refreshes: 0,
        })
    }

    /// Starts a login for one browser and returns the authorization URL.
    pub fn begin(&mut self, browser: &str) -> Url {
        let (challenge, verifier) = PkceCodeChallenge::new_random_sha256();
        let (url, state, nonce) = self
            .client
            .authorize_url(
                AuthenticationFlow::<CoreResponseType>::AuthorizationCode,
                CsrfToken::new_random,
                Nonce::new_random,
            )
            .add_scope(Scope::new("email".to_string()))
            .set_pkce_challenge(challenge)
            .url();
        self.pending.insert(
            browser.to_string(),
            PendingLogin {
                state,
                nonce,
                pkce_verifier: verifier,
                started: self.clock.now(),
            },
        );
        url
    }

    /// Handles the redirect back from the provider.
    pub fn finish(&mut self, browser: &str, callback: &Url) -> Result<SignedIn, LoginError> {
        // Single use: the transaction is gone whatever the outcome.
        let pending = self
            .pending
            .remove(browser)
            .ok_or(LoginError::UnknownLogin)?;
        if self.clock.now() - pending.started > self.config.login_lifetime {
            return Err(LoginError::LoginExpired);
        }
        let q: HashMap<String, String> = callback.query_pairs().into_owned().collect();
        let state = q.get("state").map(String::as_str).unwrap_or("");
        if !same_secret(state, pending.state.secret()) {
            return Err(LoginError::StateMismatch);
        }
        match q.get("iss") {
            Some(iss) if iss != &self.config.issuer => {
                return Err(LoginError::IssuerMismatch(iss.clone()));
            }
            None if self.config.require_authorization_response_iss => {
                return Err(LoginError::IssuerMissing);
            }
            _ => {}
        }
        if let Some(error) = q.get("error") {
            return Err(LoginError::ProviderError(error.clone()));
        }
        let code = q.get("code").ok_or(LoginError::MissingCode)?;

        let response = self
            .client
            .exchange_code(AuthorizationCode::new(code.clone()))
            .set_pkce_verifier(pending.pkce_verifier)
            .request(&self.http)
            .map_err(|e| LoginError::TokenExchange(describe(&e)))?;
        let id_token = response.id_token().ok_or(LoginError::NoIdToken)?;

        let claims = match id_token.claims(&self.verifier(), &pending.nonce) {
            Err(ClaimsVerificationError::SignatureVerification(
                SignatureVerificationError::NoMatchingKey,
            )) => {
                // Unknown key: the provider may have rotated. Refresh once.
                self.refresh_jwks().map_err(LoginError::TokenExchange)?;
                id_token.claims(&self.verifier(), &pending.nonce)
            }
            other => other,
        }
        .map_err(LoginError::IdToken)?
        .clone();

        let issuer = claims.issuer().as_str().to_string();
        let subject = claims.subject().as_str().to_string();
        self.check_tenant(&issuer, claims.additional_claims(), claims.email_verified())?;

        let email = claims.email().map(|e| e.as_str().to_string());
        let key = (issuer.clone(), subject.clone());
        let is_bootstrap_admin = self.config.bootstrap_admin.as_ref() == Some(&key);
        let record = self.users.entry(key).or_default();
        if is_bootstrap_admin {
            record.roles.insert(Role::Admin);
        }
        // The email is an attribute that may change; it is never the key.
        record.email = email.clone();
        Ok(SignedIn {
            issuer,
            subject,
            email,
            roles: record.roles.clone(),
        })
    }

    pub fn grant(&mut self, issuer: &str, subject: &str, role: Role) {
        self.users
            .entry((issuer.to_string(), subject.to_string()))
            .or_default()
            .roles
            .insert(role);
    }

    fn verifier(&self) -> IdTokenVerifier<'static, CoreJsonWebKey> {
        let now = self.clock.now();
        let skew = self.config.max_clock_skew;
        let max_age = self.config.max_token_age;
        // Default allowed algorithms (RS256 only) are kept on purpose.
        IdTokenVerifier::new_confidential_client(
            ClientId::new(self.config.client_id.clone()),
            ClientSecret::new(self.config.client_secret.clone()),
            IssuerUrl::new(self.config.issuer.clone()).expect("issuer"),
            self.jwks.clone(),
        )
        .set_time_fn(move || now)
        .set_issue_time_verifier_fn(move |iat| {
            if iat > now + skew {
                Err(format!("issued in the future ({iat})"))
            } else if now - iat > max_age {
                Err(format!("issued too long ago ({iat})"))
            } else {
                Ok(())
            }
        })
    }

    fn refresh_jwks(&mut self) -> Result<(), String> {
        self.jwks_refreshes += 1;
        self.jwks = JsonWebKeySet::fetch(&self.jwks_uri, &self.http).map_err(|e| e.to_string())?;
        Ok(())
    }

    fn check_tenant(
        &self,
        issuer: &str,
        tenant: &TenantClaims,
        email_verified: Option<bool>,
    ) -> Result<(), LoginError> {
        for rule in &self.config.allow {
            match rule {
                TenantRule::EntraTenant { issuer: i, tid } => {
                    if i == issuer && tenant.tid.as_deref() == Some(tid.as_str()) {
                        return Ok(());
                    }
                }
                TenantRule::GoogleDomain { issuer: i, hd } => {
                    if i == issuer && tenant.hd.as_deref() == Some(hd.as_str()) {
                        return if email_verified == Some(true) {
                            Ok(())
                        } else {
                            Err(LoginError::EmailNotVerified)
                        };
                    }
                }
            }
        }
        Err(LoginError::TenantNotAllowed)
    }
}

/// Error text including its sources.
fn describe(err: &dyn std::error::Error) -> String {
    let mut text = err.to_string();
    let mut source = err.source();
    while let Some(s) = source {
        text.push_str(": ");
        text.push_str(&s.to_string());
        source = s.source();
    }
    text
}
