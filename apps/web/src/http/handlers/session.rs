//! Sign-in and sign-out of the local mode (ADR-0011): a person enters the
//! install's access token once and gets a session; the token itself never
//! reaches the browser again. The session id is regenerated at sign-in and
//! the session is invalidated at sign-out (OWASP Session Management Cheat
//! Sheet, "Renew the Session ID After Any Privilege Level Change").

use crate::http::token;
use laravel::inertia::{self, props};
use laravel::prelude::*;
use laravel::session::Session;
use laravel::validation::invalid;

/// Session key set at sign-in.
pub const SIGNED_IN: &str = "signed_in";

// `max_length` takes only a literal; the build stops here if it is no longer
// config/defaults.env's MG_BEARER_MAX_CHARS.
const _: () = assert!(morrow_glow_defaults::BEARER_MAX_CHARS == 512);

#[laravel::input]
#[validate(anyone)]
pub struct SignIn {
    #[validate(required, max_length(512))] // MG_BEARER_MAX_CHARS, checked above
    pub token: String,
}

pub async fn create(session: Session) -> laravel::Result<Response> {
    if session.has(SIGNED_IN) {
        return Ok(Redirect::to("/overview").into_response());
    }
    let problem = token::read().err();
    Ok(inertia::render("SignIn", props! { problem => problem }).into_response())
}

pub async fn store(session: Session, Valid(input): Valid<SignIn>) -> laravel::Result<Redirect> {
    let accepted = token::read().is_ok_and(|t| token::matches(&t, input.token.trim()));
    if !accepted {
        invalid!(token => "This is not the access token of this install.");
    }
    session.regenerate()?;
    session.put(SIGNED_IN, true);
    Ok(Redirect::to("/overview"))
}

pub async fn destroy(session: Session) -> laravel::Result<Redirect> {
    session.invalidate()?;
    Ok(Redirect::to("/sign-in"))
}
