//! ADR-0011 validation plan, the parts that need no control plane, against a
//! mock identity provider. Each test names the plan item it covers and who
//! enforces the check: the library (`openidconnect` 4.1.0) or the product
//! (`team_login`, the reference relying party).

use chrono::TimeZone;
use openidconnect::core::CoreJsonWebKey;
use openidconnect::{
    ClaimsVerificationError as Claims, ClientId, ClientSecret, IdTokenVerifier, IssuerUrl,
    JsonWebKeySet, Nonce, SignatureVerificationError as Sig,
};
use std::collections::{BTreeSet, HashMap};
use std::str::FromStr;
use std::sync::{Arc, Mutex};
use url::Url;
use w10_oidc_mock::mock_idp::{AuthzIss, MockIdp, MockUser, Tamper, keys};
use w10_oidc_mock::team_login::{LoginError, Role, SignedIn, TeamConfig, TeamLogin, TenantRule};
use w10_oidc_mock::{Clock, Http, TeamIdToken};

const ENTRA: &str = "https://login.idp.test/tenant-a/v2.0";
const ENTRA_OTHER: &str = "https://login.idp.test/tenant-b/v2.0";
const GOOGLE: &str = "https://accounts.idp.test";

fn user(sub: &str, email: &str) -> MockUser {
    MockUser {
        sub: sub.into(),
        email: email.into(),
        email_verified: true,
        tid: Some("tenant-a".into()),
        hd: None,
    }
}

fn alice() -> MockUser {
    user("oid-alice", "alice@corp.example")
}

fn google_user(hd: Option<&str>, email_verified: bool) -> MockUser {
    MockUser {
        sub: "g-1001".into(),
        email: "dana@corp.example".into(),
        email_verified,
        tid: None,
        hd: hd.map(Into::into),
    }
}

struct World {
    clock: Clock,
    idp: Arc<Mutex<MockIdp>>,
    rp: TeamLogin,
}

fn world_with(
    issuer: &str,
    person: MockUser,
    setup_idp: impl FnOnce(&mut MockIdp),
    setup_config: impl FnOnce(&mut TeamConfig),
) -> Result<World, String> {
    let clock = Clock::new(
        chrono::Utc
            .with_ymd_and_hms(2026, 12, 11, 12, 0, 0)
            .unwrap(),
    );
    let mut idp = MockIdp::new(issuer, person, clock.clone());
    setup_idp(&mut idp);
    let mut config = TeamConfig {
        issuer: issuer.into(),
        client_id: idp.client_id.clone(),
        client_secret: idp.client_secret.clone(),
        redirect_uri: idp.redirect_uri.clone(),
        require_authorization_response_iss: true,
        allow: vec![
            TenantRule::EntraTenant {
                issuer: ENTRA.into(),
                tid: "tenant-a".into(),
            },
            TenantRule::GoogleDomain {
                issuer: GOOGLE.into(),
                hd: "corp.example".into(),
            },
        ],
        bootstrap_admin: Some((ENTRA.into(), "oid-alice".into())),
        max_clock_skew: chrono::Duration::minutes(2),
        max_token_age: chrono::Duration::minutes(10),
        login_lifetime: chrono::Duration::minutes(10),
    };
    setup_config(&mut config);
    let idp = Arc::new(Mutex::new(idp));
    let shared = Arc::clone(&idp);
    let http: Http = Box::new(move |request| Ok(shared.lock().expect("idp").handle(request)));
    let rp = TeamLogin::new(config, http, clock.clone())?;
    Ok(World { clock, idp, rp })
}

fn world() -> World {
    world_with(ENTRA, alice(), |_| {}, |_| {}).expect("world")
}

fn tampered(tamper: Tamper) -> World {
    let w = world();
    w.idp.lock().unwrap().tamper = tamper;
    w
}

fn authorize(w: &World, url: &Url) -> Url {
    w.idp
        .lock()
        .unwrap()
        .authorize(url)
        .expect("authorization request accepted")
}

fn sign_in(w: &mut World) -> Result<SignedIn, LoginError> {
    let url = w.rp.begin("browser-1");
    let callback = authorize(w, &url);
    w.rp.finish("browser-1", &callback)
}

fn with_param(url: &Url, key: &str, value: &str) -> Url {
    let pairs: Vec<(String, String)> = url
        .query_pairs()
        .into_owned()
        .map(|(k, v)| {
            if k == key {
                (k, value.to_string())
            } else {
                (k, v)
            }
        })
        .collect();
    let mut out = url.clone();
    out.query_pairs_mut().clear().extend_pairs(pairs);
    out
}

fn param(url: &Url, key: &str) -> String {
    url.query_pairs()
        .find(|(k, _)| k == key)
        .map(|(_, v)| v.into_owned())
        .unwrap_or_default()
}

fn roles(list: &[Role]) -> BTreeSet<Role> {
    list.iter().copied().collect()
}

// --- Baseline -------------------------------------------------------------

#[test]
fn happy_path_code_flow_with_pkce() {
    let mut w = world();
    let url = w.rp.begin("browser-1");
    let q: HashMap<String, String> = url.query_pairs().into_owned().collect();
    assert_eq!(q["response_type"], "code", "authorization code flow only");
    assert_eq!(q["code_challenge_method"], "S256", "PKCE with S256");
    assert!(q["scope"].split(' ').any(|s| s == "openid"));
    assert!(q.contains_key("state") && q.contains_key("nonce"));
    let callback = authorize(&w, &url);
    let signed = w.rp.finish("browser-1", &callback).expect("sign-in");
    assert_eq!(signed.issuer, ENTRA);
    assert_eq!(signed.subject, "oid-alice");
    assert_eq!(
        signed.roles,
        roles(&[Role::Admin]),
        "bootstrap admin named by (iss, sub)"
    );
}

// --- Token validation: enforced by the library ------------------------------

#[test]
fn wrong_issuer_claim_rejected() {
    let mut w = tampered(Tamper::Issuer("https://other.idp.test".into()));
    assert!(matches!(
        sign_in(&mut w),
        Err(LoginError::IdToken(Claims::InvalidIssuer(_)))
    ));
}

#[test]
fn wrong_audience_rejected() {
    let mut w = tampered(Tamper::Audiences(vec!["another-client".into()]));
    assert!(matches!(
        sign_in(&mut w),
        Err(LoginError::IdToken(Claims::InvalidAudience(_)))
    ));
}

#[test]
fn additional_untrusted_audience_rejected() {
    let mut w = world();
    let client_id = w.idp.lock().unwrap().client_id.clone();
    w.idp.lock().unwrap().tamper = Tamper::Audiences(vec![client_id, "another-client".into()]);
    assert!(matches!(
        sign_in(&mut w),
        Err(LoginError::IdToken(Claims::InvalidAudience(_)))
    ));
}

#[test]
fn expired_token_rejected() {
    let mut w = tampered(Tamper::Expired);
    assert!(matches!(
        sign_in(&mut w),
        Err(LoginError::IdToken(Claims::Expired(_)))
    ));
}

#[test]
fn nonce_of_another_login_rejected() {
    let mut w = tampered(Tamper::Nonce(Some("nonce-of-an-earlier-login".into())));
    assert!(matches!(
        sign_in(&mut w),
        Err(LoginError::IdToken(Claims::InvalidNonce(_)))
    ));
}

#[test]
fn missing_nonce_rejected() {
    let mut w = tampered(Tamper::Nonce(None));
    assert!(matches!(
        sign_in(&mut w),
        Err(LoginError::IdToken(Claims::InvalidNonce(_)))
    ));
}

#[test]
fn unsigned_token_rejected() {
    let mut w = tampered(Tamper::AlgNone);
    let result = sign_in(&mut w);
    assert!(
        matches!(
            result,
            Err(LoginError::IdToken(Claims::SignatureVerification(
                Sig::NoSignature
            )))
        ),
        "{result:?}"
    );
}

#[test]
fn hs256_keyed_with_client_secret_rejected() {
    let mut w = tampered(Tamper::Hs256WithClientSecret);
    let result = sign_in(&mut w);
    assert!(
        matches!(
            result,
            Err(LoginError::IdToken(Claims::SignatureVerification(
                Sig::DisallowedAlg(_)
            )))
        ),
        "{result:?}"
    );
}

#[test]
fn tampered_signature_rejected() {
    let mut w = tampered(Tamper::FlipSignature);
    let result = sign_in(&mut w);
    assert!(
        matches!(
            result,
            Err(LoginError::IdToken(Claims::SignatureVerification(
                Sig::CryptoError(_)
            )))
        ),
        "{result:?}"
    );
}

#[test]
fn foreign_key_with_spoofed_kid_rejected() {
    let mut w = tampered(Tamper::SignWith(keys().attacker.with_kid("k1")));
    let result = sign_in(&mut w);
    assert!(
        matches!(
            result,
            Err(LoginError::IdToken(Claims::SignatureVerification(
                Sig::CryptoError(_)
            )))
        ),
        "{result:?}"
    );
}

#[test]
fn discovery_document_naming_another_issuer_rejected() {
    let result = world_with(
        ENTRA,
        alice(),
        |idp| idp.metadata_issuer = Some("https://evil.idp.test".into()),
        |_| {},
    );
    let err = result.err().expect("discovery must fail");
    assert!(err.to_lowercase().contains("issuer"), "{err}");
}

// --- Library defaults the product must tighten ------------------------------

#[test]
fn library_default_accepts_iat_in_the_future() {
    let w = tampered(Tamper::IssuedInFuture);
    let idp = w.idp.lock().unwrap();
    let token = TeamIdToken::from_str(&idp.issue_id_token("n-1")).expect("token");
    let now = w.clock.now();
    let jwks = JsonWebKeySet::<CoreJsonWebKey>::new(vec![keys().current.public_jwk()]);
    let default_verifier = IdTokenVerifier::new_confidential_client(
        ClientId::new(idp.client_id.clone()),
        ClientSecret::new(idp.client_secret.clone()),
        IssuerUrl::new(ENTRA.into()).unwrap(),
        jwks,
    )
    .set_time_fn(move || now);
    assert!(
        token
            .claims(&default_verifier, &Nonce::new("n-1".into()))
            .is_ok(),
        "openidconnect 4.1.0 does not bound iat unless the application sets a check"
    );
}

#[test]
fn iat_in_the_future_rejected_by_product_bound() {
    let mut w = tampered(Tamper::IssuedInFuture);
    let result = sign_in(&mut w);
    assert!(
        matches!(&result, Err(LoginError::IdToken(Claims::Expired(m))) if m.contains("future")),
        "{result:?}"
    );
}

#[test]
fn unknown_key_rejected_after_one_jwks_refresh() {
    let mut w = tampered(Tamper::SignWith(keys().attacker.clone()));
    let result = sign_in(&mut w);
    assert!(
        matches!(
            result,
            Err(LoginError::IdToken(Claims::SignatureVerification(
                Sig::NoMatchingKey
            )))
        ),
        "{result:?}"
    );
    assert_eq!(w.rp.jwks_refreshes, 1, "exactly one refresh, then reject");
}

#[test]
fn key_rotation_accepted_after_jwks_refresh() {
    let mut w = world();
    w.idp.lock().unwrap().rotate_key();
    sign_in(&mut w).expect("sign-in after rotation");
    assert_eq!(w.rp.jwks_refreshes, 1);
    assert_eq!(
        w.idp.lock().unwrap().jwks_requests,
        2,
        "discovery, then one refresh"
    );
}

// --- Authorization response: enforced by the product -------------------------

#[test]
fn state_mismatch_rejected() {
    let mut w = world();
    let url = w.rp.begin("browser-1");
    let callback = with_param(&authorize(&w, &url), "state", "forged-state");
    assert_eq!(
        w.rp.finish("browser-1", &callback),
        Err(LoginError::StateMismatch)
    );
}

#[test]
fn replayed_callback_rejected() {
    let mut w = world();
    let url = w.rp.begin("browser-1");
    let callback = authorize(&w, &url);
    w.rp.finish("browser-1", &callback).expect("first use");
    assert_eq!(
        w.rp.finish("browser-1", &callback),
        Err(LoginError::UnknownLogin)
    );
}

#[test]
fn callback_in_a_browser_that_did_not_start_the_login_rejected() {
    let mut w = world();
    let url = w.rp.begin("browser-1");
    let callback = authorize(&w, &url);
    assert_eq!(
        w.rp.finish("browser-2", &callback),
        Err(LoginError::UnknownLogin)
    );
}

#[test]
fn login_csrf_with_attackers_callback_rejected() {
    // The attacker completes the provider step with their own account and
    // sends the resulting callback link to the victim.
    let mut w = world();
    w.rp.begin("victim");
    let attackers_url = w.rp.begin("attacker");
    let attackers_callback = authorize(&w, &attackers_url);
    assert_eq!(
        w.rp.finish("victim", &attackers_callback),
        Err(LoginError::StateMismatch)
    );
}

#[test]
fn expired_login_transaction_rejected() {
    let mut w = world();
    let url = w.rp.begin("browser-1");
    let callback = authorize(&w, &url);
    w.clock.advance(chrono::Duration::minutes(11));
    assert_eq!(
        w.rp.finish("browser-1", &callback),
        Err(LoginError::LoginExpired)
    );
}

#[test]
fn mix_up_other_issuer_in_authorization_response_rejected() {
    let mut w = world();
    w.idp.lock().unwrap().authz_iss = AuthzIss::Other("https://evil.idp.test".into());
    assert_eq!(
        sign_in(&mut w),
        Err(LoginError::IssuerMismatch("https://evil.idp.test".into()))
    );
}

#[test]
fn missing_iss_rejected_when_the_provider_supports_it() {
    let mut w = world();
    w.idp.lock().unwrap().authz_iss = AuthzIss::Missing;
    assert_eq!(sign_in(&mut w), Err(LoginError::IssuerMissing));
}

#[test]
fn provider_error_response_rejected() {
    let mut w = world();
    let url = w.rp.begin("browser-1");
    let callback = w.idp.lock().unwrap().deny(&url);
    assert_eq!(
        w.rp.finish("browser-1", &callback),
        Err(LoginError::ProviderError("access_denied".into()))
    );
}

#[test]
fn injected_authorization_code_rejected_by_pkce() {
    // The attacker obtains the victim's authorization code and replays it in
    // the attacker's own login, which has a valid state but another PKCE pair.
    let mut w = world();
    let victims_url = w.rp.begin("victim");
    let victims_code = param(&authorize(&w, &victims_url), "code");
    let attackers_url = w.rp.begin("attacker");
    let attackers_callback = authorize(&w, &attackers_url);
    let injected = with_param(&attackers_callback, "code", &victims_code);
    let result = w.rp.finish("attacker", &injected);
    assert!(
        matches!(&result, Err(LoginError::TokenExchange(m)) if m.contains("invalid_grant")),
        "{result:?}"
    );
}

// --- Who may sign in: enforced by the product --------------------------------

#[test]
fn user_of_another_tenant_rejected() {
    let mut person = alice();
    person.tid = Some("tenant-b".into());
    let mut w = world_with(ENTRA, person, |_| {}, |_| {}).unwrap();
    assert_eq!(sign_in(&mut w), Err(LoginError::TenantNotAllowed));
}

#[test]
fn allowed_tid_from_another_issuer_rejected() {
    // A provider that is not on the allowlist asserts the allowed tenant ID.
    let mut w = world_with(ENTRA_OTHER, alice(), |_| {}, |_| {}).unwrap();
    assert_eq!(sign_in(&mut w), Err(LoginError::TenantNotAllowed));
}

#[test]
fn google_other_domain_rejected() {
    let mut w = world_with(
        GOOGLE,
        google_user(Some("other.example"), true),
        |_| {},
        |_| {},
    )
    .unwrap();
    assert_eq!(sign_in(&mut w), Err(LoginError::TenantNotAllowed));
}

#[test]
fn google_personal_account_without_hd_rejected() {
    let mut w = world_with(GOOGLE, google_user(None, true), |_| {}, |_| {}).unwrap();
    assert_eq!(sign_in(&mut w), Err(LoginError::TenantNotAllowed));
}

#[test]
fn google_unverified_email_rejected() {
    let mut w = world_with(
        GOOGLE,
        google_user(Some("corp.example"), false),
        |_| {},
        |_| {},
    )
    .unwrap();
    assert_eq!(sign_in(&mut w), Err(LoginError::EmailNotVerified));
}

#[test]
fn google_allowed_domain_signs_in_without_roles() {
    let mut w = world_with(
        GOOGLE,
        google_user(Some("corp.example"), true),
        |_| {},
        |_| {},
    )
    .unwrap();
    let signed = sign_in(&mut w).expect("sign-in");
    assert_eq!(
        signed.roles,
        roles(&[]),
        "signed in, but no role until one is granted"
    );
}

#[test]
fn empty_allowlist_admits_nobody() {
    let mut w = world_with(ENTRA, alice(), |_| {}, |c| c.allow.clear()).unwrap();
    assert_eq!(sign_in(&mut w), Err(LoginError::TenantNotAllowed));
}

// --- Identity key (iss, sub): enforced by the product ------------------------

#[test]
fn email_change_keeps_identity_and_roles() {
    let mut w = world();
    sign_in(&mut w).expect("first sign-in");
    w.rp.grant(ENTRA, "oid-alice", Role::Editor);
    w.idp.lock().unwrap().user.email = "alice.renamed@corp.example".into();
    let signed = sign_in(&mut w).expect("second sign-in");
    assert_eq!(signed.subject, "oid-alice");
    assert_eq!(signed.email.as_deref(), Some("alice.renamed@corp.example"));
    assert_eq!(signed.roles, roles(&[Role::Editor, Role::Admin]));
}

#[test]
fn reused_email_gets_none_of_the_previous_users_roles() {
    let mut w = world_with(
        ENTRA,
        user("oid-bob", "team-lead@corp.example"),
        |_| {},
        |_| {},
    )
    .unwrap();
    sign_in(&mut w).expect("bob");
    w.rp.grant(ENTRA, "oid-bob", Role::Approver);
    // Bob leaves; the address goes to Carol, who has another subject.
    w.idp.lock().unwrap().user = user("oid-carol", "team-lead@corp.example");
    let carol = sign_in(&mut w).expect("carol");
    assert_eq!(carol.subject, "oid-carol");
    assert_eq!(carol.roles, roles(&[]));
}
