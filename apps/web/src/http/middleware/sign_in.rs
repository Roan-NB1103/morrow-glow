//! Access control of the local mode (ADR-0011; threat model D007, option L2).

use crate::http::handlers::session::SIGNED_IN;
use laravel::http::{Next, Request, Response, middleware};
use laravel::prelude::*;
use laravel::session::Session;

/// Every page but the sign-in page needs a signed-in session.
#[middleware]
pub async fn require_sign_in(session: Session, request: Request, next: Next) -> Response {
    if session.has(SIGNED_IN) {
        next.run(request).await
    } else {
        Redirect::to("/sign-in").into_response()
    }
}

/// Host names this server answers to (without port), besides those in
/// `WEB_ALLOWED_HOSTS` (comma-separated, for example a forwarding host).
const LOOPBACK_HOSTS: [&str; 3] = ["localhost", "127.0.0.1", "[::1]"];

/// Refuses a request whose `Host` header names another host, so that a web
/// page cannot reach this server through a DNS name that resolves to
/// loopback (DNS rebinding; threat model TM-C3). The framework's
/// `TrustHosts` checks nothing in the local environment, which is where the
/// Playground runs.
#[middleware]
pub async fn loopback_hosts_only(request: Request, next: Next) -> Response {
    let host = request
        .header("host")
        .unwrap_or_default()
        .to_ascii_lowercase();
    let name = match host.strip_prefix('[') {
        Some(rest) => rest.split_once(']').map(|(ip, _)| format!("[{ip}]")),
        None => host.split(':').next().map(str::to_owned),
    };
    let extra = std::env::var("WEB_ALLOWED_HOSTS").unwrap_or_default();
    let allowed = name.is_some_and(|name| {
        LOOPBACK_HOSTS.contains(&name.as_str())
            || extra
                .split(',')
                .any(|h| !h.trim().is_empty() && h.trim().eq_ignore_ascii_case(&name))
    });
    if allowed {
        next.run(request).await
    } else {
        (
            StatusCode::BAD_REQUEST,
            "This server does not serve that host.",
        )
            .into_response()
    }
}
