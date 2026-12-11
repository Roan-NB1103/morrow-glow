//! Spike for ADR-0011: Team mode sign-in through an external identity provider.
//!
//! Throwaway code, not the product. It runs the parts of the ADR-0011
//! validation plan that need no control plane against an in-process mock
//! identity provider, using the candidate library `openidconnect` 4.1.0.
//! The question it answers: which checks does the library enforce by itself,
//! and which must the product add?
//!
//! - [`mock_idp`]: a mock OpenID provider (discovery, JWKS, authorization and
//!   token endpoints) that can misbehave on purpose.
//! - [`team_login`]: a reference relying party with the product-side checks
//!   that ADR-0011 proposes.

pub mod mock_idp;
pub mod team_login;

use openidconnect::core::{
    CoreGenderClaim, CoreJweContentEncryptionAlgorithm, CoreJwsSigningAlgorithm, CoreTokenType,
};
use openidconnect::{
    AdditionalClaims, EmptyExtraTokenFields, IdToken, IdTokenClaims, IdTokenFields,
    StandardTokenResponse,
};
use serde::{Deserialize, Serialize};
use std::fmt;

/// Claims that ADR-0011 uses for the tenant allowlist: Entra ID `tid`,
/// Google Workspace `hd`. Other claims are ignored.
#[derive(Clone, Debug, Default, Deserialize, Serialize, PartialEq, Eq)]
pub struct TenantClaims {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub tid: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hd: Option<String>,
}
impl AdditionalClaims for TenantClaims {}

pub type TeamIdToken = IdToken<
    TenantClaims,
    CoreGenderClaim,
    CoreJweContentEncryptionAlgorithm,
    CoreJwsSigningAlgorithm,
>;
pub type TeamIdTokenClaims = IdTokenClaims<TenantClaims, CoreGenderClaim>;
pub type TeamTokenResponse = StandardTokenResponse<
    IdTokenFields<
        TenantClaims,
        EmptyExtraTokenFields,
        CoreGenderClaim,
        CoreJweContentEncryptionAlgorithm,
        CoreJwsSigningAlgorithm,
    >,
    CoreTokenType,
>;

/// Error of the in-process HTTP transport.
#[derive(Debug)]
pub struct HttpError(pub String);
impl fmt::Display for HttpError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}
impl std::error::Error for HttpError {}

/// The HTTP client the relying party uses. In the spike it calls the mock
/// provider in process; the product would use a real client with redirects
/// disabled.
pub type Http = Box<
    dyn Fn(openidconnect::HttpRequest) -> Result<openidconnect::HttpResponse, HttpError>
        + Send
        + Sync,
>;

/// A clock shared by the mock provider and the relying party, so that tests
/// can move time forward.
#[derive(Clone)]
pub struct Clock(std::sync::Arc<std::sync::Mutex<chrono::DateTime<chrono::Utc>>>);
impl Clock {
    pub fn new(start: chrono::DateTime<chrono::Utc>) -> Self {
        Self(std::sync::Arc::new(std::sync::Mutex::new(start)))
    }
    pub fn now(&self) -> chrono::DateTime<chrono::Utc> {
        *self.0.lock().expect("clock lock")
    }
    pub fn advance(&self, by: chrono::Duration) {
        *self.0.lock().expect("clock lock") += by;
    }
}
