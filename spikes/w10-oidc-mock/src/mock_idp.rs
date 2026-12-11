//! In-process mock OpenID provider.
//!
//! It serves discovery, JWKS and token requests through [`MockIdp::handle`],
//! and stands in for the browser round trip to the authorization endpoint
//! through [`MockIdp::authorize`]. The user always authenticates
//! successfully; the provider then misbehaves as [`Tamper`] and
//! [`AuthzIss`] say. Keys are generated at run time and never written to disk.

use crate::{Clock, TeamIdToken, TeamIdTokenClaims, TenantClaims};
use base64::Engine;
use base64::engine::general_purpose::{STANDARD, URL_SAFE_NO_PAD};
use openidconnect::core::{
    CoreHmacKey, CoreJsonWebKey, CoreJwsSigningAlgorithm, CoreRsaPrivateSigningKey,
};
use openidconnect::{
    Audience, EndUserEmail, HttpRequest, HttpResponse, IssuerUrl, JsonWebKeyId, Nonce,
    PrivateSigningKey, StandardClaims, SubjectIdentifier,
};
use rand::RngCore;
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::sync::OnceLock;
use url::Url;

/// An RSA key pair held in memory, with a key ID.
#[derive(Clone)]
pub struct TestKey {
    pub kid: String,
    pem: String,
}

impl TestKey {
    fn generate(kid: &str) -> Self {
        use rsa::pkcs1::{EncodeRsaPrivateKey, LineEnding};
        let key =
            rsa::RsaPrivateKey::new(&mut rand::rngs::OsRng, 2048).expect("RSA key generation");
        let pem = key
            .to_pkcs1_pem(LineEnding::LF)
            .expect("PEM encoding")
            .to_string();
        Self {
            kid: kid.to_string(),
            pem,
        }
    }

    /// The same key pair under another key ID (for the `kid` spoofing case).
    pub fn with_kid(&self, kid: &str) -> Self {
        Self {
            kid: kid.to_string(),
            pem: self.pem.clone(),
        }
    }

    pub fn signer(&self) -> CoreRsaPrivateSigningKey {
        CoreRsaPrivateSigningKey::from_pem(&self.pem, Some(JsonWebKeyId::new(self.kid.clone())))
            .expect("signing key")
    }

    pub fn public_jwk(&self) -> CoreJsonWebKey {
        self.signer().as_verification_key()
    }
}

/// Keys shared by all tests of one run: the provider's current key, the key it
/// rotates to, and a key the provider never published.
pub struct Keys {
    pub current: TestKey,
    pub next: TestKey,
    pub attacker: TestKey,
}

pub fn keys() -> &'static Keys {
    static KEYS: OnceLock<Keys> = OnceLock::new();
    KEYS.get_or_init(|| Keys {
        current: TestKey::generate("k1"),
        next: TestKey::generate("k2"),
        attacker: TestKey::generate("attacker"),
    })
}

/// The person who signs in at the provider.
#[derive(Clone, Debug)]
pub struct MockUser {
    pub sub: String,
    pub email: String,
    pub email_verified: bool,
    pub tid: Option<String>,
    pub hd: Option<String>,
}

/// How the provider alters the ID token it issues.
#[derive(Clone)]
pub enum Tamper {
    None,
    Issuer(String),
    Audiences(Vec<String>),
    /// `exp` one second before the current time.
    Expired,
    /// `iat` one hour after the current time.
    IssuedInFuture,
    /// Replace the nonce (`None` removes the claim).
    Nonce(Option<String>),
    /// Unsigned token (`alg: none`).
    AlgNone,
    /// HS256, keyed with the client secret.
    Hs256WithClientSecret,
    /// Sign with this key instead of the published one.
    SignWith(TestKey),
    /// Flip one bit of a valid signature.
    FlipSignature,
}

/// The `iss` parameter of the authorization response (RFC 9207).
#[derive(Clone)]
pub enum AuthzIss {
    Correct,
    Missing,
    Other(String),
}

struct CodeGrant {
    redirect_uri: String,
    code_challenge: String,
    nonce: String,
    user: MockUser,
}

pub struct MockIdp {
    pub issuer: String,
    pub client_id: String,
    pub client_secret: String,
    pub redirect_uri: String,
    /// Keys in the JWKS document.
    pub published: Vec<TestKey>,
    /// Key that signs ID tokens.
    pub signing: TestKey,
    pub user: MockUser,
    pub tamper: Tamper,
    pub authz_iss: AuthzIss,
    /// Issuer value in the discovery document, if it differs (mix-up).
    pub metadata_issuer: Option<String>,
    pub clock: Clock,
    pub jwks_requests: u32,
    codes: HashMap<String, CodeGrant>,
}

fn random_token() -> String {
    let mut bytes = [0u8; 32];
    rand::rngs::OsRng.fill_bytes(&mut bytes);
    URL_SAFE_NO_PAD.encode(bytes)
}

fn json(status: u16, body: serde_json::Value) -> HttpResponse {
    http::Response::builder()
        .status(status)
        .header(http::header::CONTENT_TYPE, "application/json")
        .body(serde_json::to_vec(&body).expect("JSON"))
        .expect("response")
}

fn oauth_error(error: &str) -> HttpResponse {
    json(400, serde_json::json!({ "error": error }))
}

impl MockIdp {
    pub fn new(issuer: &str, user: MockUser, clock: Clock) -> Self {
        let keys = keys();
        Self {
            issuer: issuer.to_string(),
            client_id: "morrow-glow-team".to_string(),
            client_secret: random_token(),
            redirect_uri: "https://team.example.org/auth/callback".to_string(),
            published: vec![keys.current.clone()],
            signing: keys.current.clone(),
            user,
            tamper: Tamper::None,
            authz_iss: AuthzIss::Correct,
            metadata_issuer: None,
            clock,
            jwks_requests: 0,
            codes: HashMap::new(),
        }
    }

    /// Rotate the signing key: publish only the next key and sign with it.
    pub fn rotate_key(&mut self) {
        let next = keys().next.clone();
        self.published = vec![next.clone()];
        self.signing = next;
    }

    /// HTTP endpoints: discovery, JWKS, token.
    pub fn handle(&mut self, request: HttpRequest) -> HttpResponse {
        let uri = request.uri().to_string();
        let path = uri.strip_prefix(&self.issuer).unwrap_or("");
        match (request.method().as_str(), path) {
            ("GET", "/.well-known/openid-configuration") => json(200, self.metadata()),
            ("GET", "/jwks") => {
                self.jwks_requests += 1;
                let keys: Vec<CoreJsonWebKey> =
                    self.published.iter().map(TestKey::public_jwk).collect();
                json(200, serde_json::json!({ "keys": keys }))
            }
            ("POST", "/token") => self.token(&request),
            _ => json(404, serde_json::json!({ "error": "not_found" })),
        }
    }

    fn metadata(&self) -> serde_json::Value {
        serde_json::json!({
            "issuer": self.metadata_issuer.clone().unwrap_or_else(|| self.issuer.clone()),
            "authorization_endpoint": format!("{}/authorize", self.issuer),
            "token_endpoint": format!("{}/token", self.issuer),
            "jwks_uri": format!("{}/jwks", self.issuer),
            "response_types_supported": ["code"],
            "subject_types_supported": ["public"],
            "id_token_signing_alg_values_supported": ["RS256"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["client_secret_basic"],
            "authorization_response_iss_parameter_supported": true
        })
    }

    /// The browser round trip: checks the authorization request the way a
    /// strict provider would, then returns the redirect back to the client.
    pub fn authorize(&mut self, request: &Url) -> Result<Url, String> {
        if request.as_str().split('?').next() != Some(format!("{}/authorize", self.issuer).as_str())
        {
            return Err(format!("wrong authorization endpoint: {request}"));
        }
        let q: HashMap<String, String> = request.query_pairs().into_owned().collect();
        let get = |k: &str| q.get(k).cloned().ok_or_else(|| format!("missing {k}"));
        if get("response_type")? != "code" {
            return Err("only the authorization code flow is allowed".into());
        }
        if get("client_id")? != self.client_id {
            return Err("unknown client".into());
        }
        let redirect_uri = get("redirect_uri")?;
        if redirect_uri != self.redirect_uri {
            return Err("redirect URI does not match exactly".into());
        }
        if !get("scope")?.split(' ').any(|s| s == "openid") {
            return Err("openid scope missing".into());
        }
        if get("code_challenge_method")? != "S256" {
            return Err("PKCE with S256 required".into());
        }
        let code_challenge = get("code_challenge")?;
        let nonce = get("nonce")?;
        let state = get("state")?;

        let code = random_token();
        self.codes.insert(
            code.clone(),
            CodeGrant {
                redirect_uri: redirect_uri.clone(),
                code_challenge,
                nonce,
                user: self.user.clone(),
            },
        );
        let mut back = Url::parse(&redirect_uri).map_err(|e| e.to_string())?;
        {
            let mut pairs = back.query_pairs_mut();
            pairs
                .append_pair("code", &code)
                .append_pair("state", &state);
            match &self.authz_iss {
                AuthzIss::Correct => {
                    pairs.append_pair("iss", &self.issuer);
                }
                AuthzIss::Other(iss) => {
                    pairs.append_pair("iss", iss);
                }
                AuthzIss::Missing => {}
            }
        }
        Ok(back)
    }

    /// The browser round trip when the user cancels at the provider.
    pub fn deny(&self, request: &Url) -> Url {
        let q: HashMap<String, String> = request.query_pairs().into_owned().collect();
        let mut back = Url::parse(&self.redirect_uri).expect("redirect URI");
        back.query_pairs_mut()
            .append_pair("error", "access_denied")
            .append_pair("state", q.get("state").map(String::as_str).unwrap_or(""))
            .append_pair("iss", &self.issuer);
        back
    }

    fn token(&mut self, request: &HttpRequest) -> HttpResponse {
        // Client authentication: client_secret_basic.
        let authenticated = request
            .headers()
            .get(http::header::AUTHORIZATION)
            .and_then(|h| h.to_str().ok())
            .and_then(|h| h.strip_prefix("Basic "))
            .and_then(|b| STANDARD.decode(b).ok())
            .and_then(|b| String::from_utf8(b).ok())
            .is_some_and(|pair| pair == format!("{}:{}", self.client_id, self.client_secret));
        if !authenticated {
            return oauth_error("invalid_client");
        }
        let form: HashMap<String, String> = url::form_urlencoded::parse(request.body())
            .into_owned()
            .collect();
        if form.get("grant_type").map(String::as_str) != Some("authorization_code") {
            return oauth_error("unsupported_grant_type");
        }
        // A code is single-use: it is removed whatever happens next.
        let Some(grant) = form.get("code").and_then(|c| self.codes.remove(c)) else {
            return oauth_error("invalid_grant");
        };
        if form.get("redirect_uri") != Some(&grant.redirect_uri) {
            return oauth_error("invalid_grant");
        }
        let verifier = form.get("code_verifier").cloned().unwrap_or_default();
        let challenge = URL_SAFE_NO_PAD.encode(Sha256::digest(verifier.as_bytes()));
        if verifier.is_empty() || challenge != grant.code_challenge {
            return oauth_error("invalid_grant");
        }
        json(
            200,
            serde_json::json!({
                "access_token": random_token(),
                "token_type": "Bearer",
                "expires_in": 300,
                "id_token": self.id_token(&grant),
            }),
        )
    }

    /// An ID token for the current user and nonce, issued outside the code
    /// flow, to test a verifier on its own.
    pub fn issue_id_token(&self, nonce: &str) -> String {
        self.id_token(&CodeGrant {
            redirect_uri: self.redirect_uri.clone(),
            code_challenge: String::new(),
            nonce: nonce.to_string(),
            user: self.user.clone(),
        })
    }

    fn id_token(&self, grant: &CodeGrant) -> String {
        let now = self.clock.now();
        let user = &grant.user;
        let mut claims = TeamIdTokenClaims::new(
            IssuerUrl::new(self.issuer.clone()).expect("issuer"),
            vec![Audience::new(self.client_id.clone())],
            now + chrono::Duration::minutes(5),
            now,
            StandardClaims::new(SubjectIdentifier::new(user.sub.clone()))
                .set_email(Some(EndUserEmail::new(user.email.clone())))
                .set_email_verified(Some(user.email_verified)),
            TenantClaims {
                tid: user.tid.clone(),
                hd: user.hd.clone(),
            },
        )
        .set_nonce(Some(Nonce::new(grant.nonce.clone())));

        let mut signing = self.signing.clone();
        match &self.tamper {
            Tamper::None | Tamper::FlipSignature => {}
            Tamper::Issuer(iss) => {
                claims = claims.set_issuer(IssuerUrl::new(iss.clone()).expect("issuer"))
            }
            Tamper::Audiences(auds) => {
                claims = claims.set_audiences(auds.iter().cloned().map(Audience::new).collect())
            }
            Tamper::Expired => claims = claims.set_expiration(now - chrono::Duration::seconds(1)),
            Tamper::IssuedInFuture => {
                claims = claims
                    .set_issue_time(now + chrono::Duration::hours(1))
                    .set_expiration(now + chrono::Duration::hours(2))
            }
            Tamper::Nonce(n) => claims = claims.set_nonce(n.clone().map(Nonce::new)),
            Tamper::AlgNone => {
                let header = URL_SAFE_NO_PAD.encode(br#"{"alg":"none","typ":"JWT"}"#);
                let payload = URL_SAFE_NO_PAD.encode(serde_json::to_vec(&claims).expect("claims"));
                return format!("{header}.{payload}.");
            }
            Tamper::Hs256WithClientSecret => {
                let key = CoreHmacKey::new(self.client_secret.as_bytes());
                return TeamIdToken::new(
                    claims,
                    &key,
                    CoreJwsSigningAlgorithm::HmacSha256,
                    None,
                    None,
                )
                .expect("HS256 token")
                .to_string();
            }
            Tamper::SignWith(key) => signing = key.clone(),
        }
        let token = TeamIdToken::new(
            claims,
            &signing.signer(),
            CoreJwsSigningAlgorithm::RsaSsaPkcs1V15Sha256,
            None,
            None,
        )
        .expect("RS256 token")
        .to_string();
        if let Tamper::FlipSignature = self.tamper {
            let (head, sig) = token.rsplit_once('.').expect("JWT");
            let mut bytes = URL_SAFE_NO_PAD.decode(sig).expect("signature");
            bytes[0] ^= 0x01;
            return format!("{head}.{}", URL_SAFE_NO_PAD.encode(bytes));
        }
        token
    }
}
