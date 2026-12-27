//! Control Plane (`GRAND_DESIGN.md`, "Rust Control Plane (Axum)"): the
//! platform's read API for the UI and agents. This is the frame of the
//! application (roadmap "Re-plan 2026-12-22"): local demo mode only, read
//! only, served on loopback. Every route but the health check needs the
//! per-install access token (`token`; ADR-0011, Local mode).
//!
//! A request whose `Host` header names a host that is not allowed is refused,
//! so a web page cannot reach the API through a DNS name that resolves to
//! loopback (DNS rebinding). Every response carries the headers of the OWASP
//! REST Security Cheat Sheet that apply to plain HTTP on loopback.

pub mod catalog;
mod config;
pub mod metrics;
pub mod ontology;
pub mod overview;
pub mod store;
pub mod token;

pub use config::{Command, Config, DEFAULT_HOSTS, DEFAULT_LISTEN, help, listen_addr, parse};
pub use store::{DbtSource, Sources, Store};
pub use token::Token;

use axum::Router;
use axum::body::Body;
use axum::extract::State;
use axum::http::{HeaderValue, Request, StatusCode, header};
use axum::middleware::{self, Next};
use axum::response::{IntoResponse, Response};
use axum::routing::get;
use serde_json::{Value, json};
use std::future::Future;
use std::sync::Arc;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");
/// Every route; `openapi.json` describes exactly these paths.
pub const ROUTES: [&str; 6] = [
    "/api/v1/catalog",
    "/api/v1/health",
    "/api/v1/metrics",
    "/api/v1/ontology",
    "/api/v1/openapi.json",
    "/api/v1/overview",
];
pub const OPENAPI: &str = include_str!("openapi.json");

/// Headers on every response (OWASP REST Security Cheat Sheet, "Security
/// headers"; HSTS does not apply to plain HTTP on loopback).
pub const SECURITY_HEADERS: [(header::HeaderName, &str); 4] = [
    (header::CACHE_CONTROL, "no-store"),
    (header::CONTENT_SECURITY_POLICY, "frame-ancestors 'none'"),
    (header::X_CONTENT_TYPE_OPTIONS, "nosniff"),
    (header::X_FRAME_OPTIONS, "DENY"),
];

#[derive(Clone)]
struct AppState {
    allowed_hosts: Arc<Vec<String>>,
    token: Option<Arc<Token>>,
    store: Arc<Store>,
}

pub fn router(config: &Config) -> Router {
    let state = AppState {
        allowed_hosts: Arc::new(config.allowed_hosts.clone()),
        token: config.token.clone().map(Arc::new),
        store: Arc::new(Store::new(config.sources.clone())),
    };
    Router::new()
        .route(ROUTES[0], get(catalog))
        .route(ROUTES[1], get(health))
        .route(ROUTES[2], get(metrics))
        .route(ROUTES[3], get(ontology))
        .route(ROUTES[4], get(openapi))
        .route(ROUTES[5], get(overview))
        .fallback(not_found)
        .method_not_allowed_fallback(method_not_allowed)
        .layer(middleware::from_fn_with_state(state.clone(), guard))
        .with_state(state)
}

/// True when this process runs in a Docker or Podman container (their marker
/// files); `--container` is refused elsewhere.
pub fn in_container() -> bool {
    ["/.dockerenv", "/run/.containerenv"]
        .iter()
        .any(|marker| std::path::Path::new(marker).exists())
}

/// The `health` command: GET /api/v1/health on `addr` must answer 200.
pub fn probe(addr: std::net::SocketAddr) -> Result<(), String> {
    use std::io::{Read, Write};
    let timeout = std::time::Duration::from_secs(3);
    let mut stream =
        std::net::TcpStream::connect_timeout(&addr, timeout).map_err(|e| format!("{addr}: {e}"))?;
    stream
        .set_read_timeout(Some(timeout))
        .map_err(|e| e.to_string())?;
    let request = "GET /api/v1/health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n";
    stream
        .write_all(request.as_bytes())
        .map_err(|e| e.to_string())?;
    let mut head = [0u8; 12];
    stream
        .read_exact(&mut head)
        .map_err(|e| format!("{addr}: {e}"))?;
    if head == *b"HTTP/1.1 200" {
        Ok(())
    } else {
        Err(format!("{addr}: {}", String::from_utf8_lossy(&head)))
    }
}

/// Serves until `shutdown` completes. Refuses a listener that is not on
/// loopback, whatever the caller checked before; with `--container`, the
/// unspecified address is accepted too.
pub async fn serve(
    listener: tokio::net::TcpListener,
    config: Config,
    shutdown: impl Future<Output = ()> + Send + 'static,
) -> std::io::Result<()> {
    let local = listener.local_addr()?;
    if !(local.ip().is_loopback() || config.container && local.ip().is_unspecified()) {
        return Err(std::io::Error::other(format!(
            "{local} is not a loopback address"
        )));
    }
    axum::serve(listener, router(&config))
        .with_graceful_shutdown(shutdown)
        .await
}

/// An RFC 9457 problem; `code` is a stable, machine-readable extension.
pub fn problem(status: StatusCode, code: &str, detail: &str) -> Response {
    let body = json!({
        "type": "about:blank",
        "title": status.canonical_reason().unwrap_or("Error"),
        "status": status.as_u16(),
        "detail": detail,
        "code": code,
    });
    (
        status,
        [(header::CONTENT_TYPE, "application/problem+json")],
        body.to_string(),
    )
        .into_response()
}

async fn guard(State(state): State<AppState>, request: Request<Body>, next: Next) -> Response {
    let host = request
        .headers()
        .get(header::HOST)
        .and_then(|v| v.to_str().ok());
    let mut response = if !host.is_some_and(|host| host_allowed(host, &state.allowed_hosts)) {
        problem(
            StatusCode::FORBIDDEN,
            "host_not_allowed",
            "The Host header does not name a host that this server serves.",
        )
    } else if !authorized(&state, &request) {
        let mut response = problem(
            StatusCode::UNAUTHORIZED,
            "unauthorized",
            "This route needs the access token as `Authorization: Bearer <token>`.",
        );
        response.headers_mut().insert(
            header::WWW_AUTHENTICATE,
            HeaderValue::from_static("Bearer realm=\"morrow-glow\""),
        );
        response
    } else {
        next.run(request).await
    };
    for (name, value) in SECURITY_HEADERS {
        response
            .headers_mut()
            .insert(name, HeaderValue::from_static(value));
    }
    response
}

/// The health check is open (Compose and the `health` command probe it);
/// every other route needs the token, when the server has one.
fn authorized(state: &AppState, request: &Request<Body>) -> bool {
    let Some(token) = &state.token else {
        return true;
    };
    if request.uri().path() == ROUTES[1] {
        return true;
    }
    request
        .headers()
        .get(header::AUTHORIZATION)
        .and_then(|v| v.to_str().ok())
        .and_then(Token::bearer)
        .is_some_and(|presented| token.matches(presented))
}

/// `host` is a Host header value: a name or a bracketed IPv6 address, then an
/// optional `:port`.
fn host_allowed(host: &str, allowed: &[String]) -> bool {
    let host = host.to_ascii_lowercase();
    let name = match host.strip_prefix('[') {
        Some(rest) => rest.split_once(']').map(|(ip, _)| format!("[{ip}]")),
        None => host.split(':').next().map(str::to_owned),
    };
    name.is_some_and(|name| allowed.contains(&name))
}

async fn health() -> Response {
    let body = json!({"status": "ok", "service": "control-plane", "mode": "local-demo", "version": VERSION});
    axum::Json(body).into_response()
}

async fn openapi() -> Response {
    ([(header::CONTENT_TYPE, "application/json")], OPENAPI).into_response()
}

async fn overview(State(state): State<AppState>) -> Response {
    from_snapshot(state, overview::overview).await
}

async fn catalog(State(state): State<AppState>) -> Response {
    from_snapshot(state, catalog::catalog).await
}

async fn metrics(State(state): State<AppState>) -> Response {
    from_sources(state, metrics::metrics).await
}

async fn ontology(State(state): State<AppState>) -> Response {
    from_snapshot(state, ontology::ontology).await
}

/// Answers from the configured sources alone, read off the async runtime.
async fn from_sources(state: AppState, view: fn(&store::Sources) -> Value) -> Response {
    let store = Arc::clone(&state.store);
    match tokio::task::spawn_blocking(move || view(store.sources())).await {
        Ok(body) => axum::Json(body).into_response(),
        Err(_) => problem(
            StatusCode::INTERNAL_SERVER_ERROR,
            "internal",
            "Reading the sources failed.",
        ),
    }
}

/// Answers from the store's snapshot, read off the async runtime.
async fn from_snapshot(
    state: AppState,
    view: fn(&store::Sources, &store::Snapshot) -> Value,
) -> Response {
    let store = Arc::clone(&state.store);
    let result =
        tokio::task::spawn_blocking(move || view(store.sources(), &store.snapshot())).await;
    match result {
        Ok(body) => axum::Json(body).into_response(),
        Err(_) => problem(
            StatusCode::INTERNAL_SERVER_ERROR,
            "internal",
            "Reading the metadata failed.",
        ),
    }
}

async fn not_found() -> Response {
    problem(
        StatusCode::NOT_FOUND,
        "not_found",
        "No resource at this path.",
    )
}

async fn method_not_allowed() -> Response {
    problem(
        StatusCode::METHOD_NOT_ALLOWED,
        "method_not_allowed",
        "The API is read only.",
    )
}
