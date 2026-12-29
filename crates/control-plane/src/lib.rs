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
mod http1;
pub mod metrics;
pub mod ontology;
pub mod overview;
pub mod runs;
#[allow(dead_code)] // used by the object store reader of E2b part 2 (next PR)
mod sigv4;
pub mod store;
pub mod token;

pub use config::{Command, Config, DEFAULT_HOSTS, default_listen, help, listen_addr, parse};
pub use store::{DbtSource, Sources, Store};
pub use token::Token;

use axum::Router;
use axum::body::Body;
use axum::extract::Path;
use axum::extract::State;
use axum::http::{HeaderValue, Request, StatusCode, header};
use axum::middleware::{self, Next};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use serde_json::{Value, json};
use std::future::Future;
use std::sync::Arc;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");
/// Every route; `openapi.json` describes exactly these paths.
pub const ROUTES: [&str; 12] = [
    "/api/v1/catalog",
    "/api/v1/health",
    "/api/v1/metrics",
    "/api/v1/ontology",
    "/api/v1/openapi.json",
    "/api/v1/overview",
    "/api/v1/pipelines",
    "/api/v1/runs",
    "/api/v1/runs/{id}",
    "/api/v1/runs/{id}/cancel",
    "/api/v1/runs/{id}/events",
    "/api/v1/runs/{id}/output",
];
/// The only principal of the local mode: whoever holds the install's token.
pub const LOCAL_PRINCIPAL: &str = "local";
/// The largest JSON body a POST accepts: a run request is a few dozen bytes
/// (project choice; the 413 answer names it).
pub const MAX_BODY_BYTES: usize = 4096;
/// `health` gives up after this long; below the 5 s timeout of the Compose
/// health checks that run it, so that Compose sees our message.
const PROBE_TIMEOUT: std::time::Duration = std::time::Duration::from_secs(3);
/// The status line of a healthy answer.
const OK_STATUS_LINE: &[u8] = b"HTTP/1.1 200";
/// `%` and two hexadecimal digits (RFC 3986 section 2.1).
const PERCENT_ESCAPE_BYTES: usize = 3;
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
    dagster: Option<Arc<runs::Dagster>>,
    store: Arc<Store>,
}

pub fn router(config: &Config) -> Router {
    let state = AppState {
        allowed_hosts: Arc::new(config.allowed_hosts.clone()),
        token: config.token.clone().map(Arc::new),
        dagster: config.dagster.clone().map(Arc::new),
        store: Arc::new(Store::new(config.sources.clone())),
    };
    Router::new()
        .route(ROUTES[0], get(catalog))
        .route(ROUTES[1], get(health))
        .route(ROUTES[2], get(metrics))
        .route(ROUTES[3], get(ontology))
        .route(ROUTES[4], get(openapi))
        .route(ROUTES[5], get(overview))
        .route(ROUTES[6], get(pipelines))
        .route(ROUTES[7], get(runs_list).post(runs_launch))
        .route(ROUTES[8], get(runs_get))
        .route(ROUTES[9], post(runs_cancel))
        .route(ROUTES[10], get(runs_events))
        .route(ROUTES[11], get(runs_output))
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
pub fn probe(addr: std::net::SocketAddr, path: &str) -> Result<(), String> {
    use std::io::{Read, Write};
    let timeout = PROBE_TIMEOUT;
    let mut stream =
        std::net::TcpStream::connect_timeout(&addr, timeout).map_err(|e| format!("{addr}: {e}"))?;
    stream
        .set_read_timeout(Some(timeout))
        .map_err(|e| e.to_string())?;
    let request = format!("GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n");
    stream
        .write_all(request.as_bytes())
        .map_err(|e| e.to_string())?;
    let mut head = [0u8; OK_STATUS_LINE.len()];
    stream
        .read_exact(&mut head)
        .map_err(|e| format!("{addr}: {e}"))?;
    if head == OK_STATUS_LINE {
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
        "This path does not accept this method.",
    )
}

/// The orchestrator, or the answer that there is none.
fn dagster(state: &AppState) -> Result<Arc<runs::Dagster>, Response> {
    state.dagster.clone().ok_or_else(|| {
        problem(
            StatusCode::SERVICE_UNAVAILABLE,
            "orchestrator_not_configured",
            "This Control Plane has no orchestrator (--dagster-url).",
        )
    })
}

fn failure(failure: runs::Failure) -> Response {
    match failure {
        runs::Failure::NotFound => problem(
            StatusCode::NOT_FOUND,
            "run_not_found",
            "No run has this id.",
        ),
        runs::Failure::Unavailable(detail) => problem(
            StatusCode::SERVICE_UNAVAILABLE,
            "orchestrator_unavailable",
            &detail,
        ),
        runs::Failure::Error(detail) => {
            problem(StatusCode::BAD_GATEWAY, "orchestrator_error", &detail)
        }
    }
}

async fn runs_list(
    State(state): State<AppState>,
    axum::extract::RawQuery(query): axum::extract::RawQuery,
) -> Response {
    let dagster = match dagster(&state) {
        Ok(d) => d,
        Err(r) => return r,
    };
    let mut limit = runs::DEFAULT_RUNS;
    for pair in query
        .as_deref()
        .unwrap_or("")
        .split('&')
        .filter(|p| !p.is_empty())
    {
        match pair.split_once('=') {
            Some(("limit", v)) => match v.parse::<u32>() {
                Ok(n) if (1..=runs::MAX_RUNS).contains(&n) => limit = n,
                _ => {
                    return problem(
                        StatusCode::BAD_REQUEST,
                        "invalid_parameter",
                        &format!("limit is 1 to {}.", runs::MAX_RUNS),
                    );
                }
            },
            _ => {
                return problem(
                    StatusCode::BAD_REQUEST,
                    "invalid_parameter",
                    "The only parameter is limit.",
                );
            }
        }
    }
    match runs::list(&dagster, limit).await {
        Ok(body) => axum::Json(body).into_response(),
        Err(f) => failure(f),
    }
}

async fn runs_launch(
    State(state): State<AppState>,
    headers: axum::http::HeaderMap,
    body: axum::body::Bytes,
) -> Response {
    let dagster = match dagster(&state) {
        Ok(d) => d,
        Err(r) => return r,
    };
    let key = if body.is_empty() {
        None
    } else {
        let json_type = headers
            .get(header::CONTENT_TYPE)
            .and_then(|v| v.to_str().ok())
            .is_some_and(|v| {
                v.split(';')
                    .next()
                    .is_some_and(|t| t.trim().eq_ignore_ascii_case("application/json"))
            });
        if !json_type {
            return problem(
                StatusCode::UNSUPPORTED_MEDIA_TYPE,
                "unsupported_media_type",
                "The body is application/json.",
            );
        }
        if body.len() > MAX_BODY_BYTES {
            return problem(
                StatusCode::PAYLOAD_TOO_LARGE,
                "payload_too_large",
                &format!("The body has at most {MAX_BODY_BYTES} bytes."),
            );
        }
        let Ok(Value::Object(fields)) = serde_json::from_slice::<Value>(&body) else {
            return problem(
                StatusCode::BAD_REQUEST,
                "invalid_body",
                "The body is a JSON object.",
            );
        };
        if let Some(name) = fields.keys().find(|k| k.as_str() != "idempotency_key") {
            return problem(
                StatusCode::BAD_REQUEST,
                "invalid_body",
                &format!("Unknown field {name:?}."),
            );
        }
        match fields.get("idempotency_key") {
            None | Some(Value::Null) => None,
            Some(Value::String(k)) if runs::valid_key(k) => Some(k.clone()),
            Some(_) => {
                return problem(
                    StatusCode::BAD_REQUEST,
                    "invalid_body",
                    "idempotency_key has 1 to 64 characters of A-Z a-z 0-9 - _.",
                );
            }
        }
    };
    match runs::launch(&dagster, key.as_deref(), LOCAL_PRINCIPAL).await {
        Ok((run, started)) => {
            runs::audit(
                "run.launch",
                LOCAL_PRINCIPAL,
                &run["id"],
                if started { "started" } else { "existing" },
            );
            let status = if started {
                StatusCode::CREATED
            } else {
                StatusCode::OK
            };
            let location = format!("/api/v1/runs/{}", run["id"].as_str().unwrap_or(""));
            let mut response = (status, axum::Json(run)).into_response();
            if let Ok(value) = HeaderValue::from_str(&location) {
                response.headers_mut().insert(header::LOCATION, value);
            }
            response
        }
        Err(f) => {
            runs::audit("run.launch", LOCAL_PRINCIPAL, &Value::Null, "failed");
            failure(f)
        }
    }
}

async fn pipelines(State(state): State<AppState>) -> Response {
    let dagster = match dagster(&state) {
        Ok(d) => d,
        Err(r) => return r,
    };
    match runs::pipelines(&dagster).await {
        Ok(body) => axum::Json(body).into_response(),
        Err(f) => failure(f),
    }
}

async fn runs_get(State(state): State<AppState>, Path(id): Path<String>) -> Response {
    let dagster = match dagster(&state) {
        Ok(d) => d,
        Err(r) => return r,
    };
    if !runs::valid_run_id(&id) {
        return problem(
            StatusCode::NOT_FOUND,
            "run_not_found",
            "No run has this id.",
        );
    }
    match runs::get(&dagster, &id).await {
        Ok(run) => axum::Json(run).into_response(),
        Err(f) => failure(f),
    }
}

/// The query string's parameters, percent-decoded; None when one is not
/// valid percent-encoded UTF-8.
fn query_params(raw: Option<&str>) -> Option<Vec<(String, String)>> {
    fn decode(s: &str) -> Option<String> {
        let bytes = s.as_bytes();
        let mut out = Vec::with_capacity(bytes.len());
        let mut i = 0;
        while i < bytes.len() {
            match bytes[i] {
                b'%' => {
                    let hex =
                        std::str::from_utf8(bytes.get(i + 1..i + PERCENT_ESCAPE_BYTES)?).ok()?;
                    out.push(u8::from_str_radix(hex, 16).ok()?); // hexadecimal
                    i += PERCENT_ESCAPE_BYTES;
                }
                b'+' => {
                    out.push(b' ');
                    i += 1;
                }
                b => {
                    out.push(b);
                    i += 1;
                }
            }
        }
        String::from_utf8(out).ok()
    }
    raw.unwrap_or("")
        .split('&')
        .filter(|p| !p.is_empty())
        .map(|p| {
            let (k, v) = p.split_once('=').unwrap_or((p, ""));
            Some((decode(k)?, decode(v)?))
        })
        .collect()
}

fn bad_parameter(detail: &str) -> Response {
    problem(StatusCode::BAD_REQUEST, "invalid_parameter", detail)
}

async fn runs_events(
    State(state): State<AppState>,
    Path(id): Path<String>,
    axum::extract::RawQuery(query): axum::extract::RawQuery,
) -> Response {
    let dagster = match dagster(&state) {
        Ok(d) => d,
        Err(r) => return r,
    };
    if !runs::valid_run_id(&id) {
        return problem(
            StatusCode::NOT_FOUND,
            "run_not_found",
            "No run has this id.",
        );
    }
    let Some(params) = query_params(query.as_deref()) else {
        return bad_parameter("The query string is not valid.");
    };
    let (mut after, mut limit) = (None, runs::DEFAULT_EVENTS);
    for (name, value) in params {
        match name.as_str() {
            "after" if runs::valid_cursor(&value) => after = Some(value),
            "after" => return bad_parameter("after is a cursor that this API returned."),
            "limit" => match value.parse::<u64>() {
                Ok(n) if (1..=runs::MAX_EVENTS).contains(&n) => limit = n,
                _ => return bad_parameter(&format!("limit is 1 to {}.", runs::MAX_EVENTS)),
            },
            _ => return bad_parameter("Unknown parameter: the parameters are after and limit."),
        }
    }
    match runs::events(&dagster, &id, after.as_deref(), limit).await {
        Ok(events) => axum::Json(events).into_response(),
        Err(f) => failure(f),
    }
}

async fn runs_output(
    State(state): State<AppState>,
    Path(id): Path<String>,
    axum::extract::RawQuery(query): axum::extract::RawQuery,
) -> Response {
    let dagster = match dagster(&state) {
        Ok(d) => d,
        Err(r) => return r,
    };
    if !runs::valid_run_id(&id) {
        return problem(
            StatusCode::NOT_FOUND,
            "run_not_found",
            "No run has this id.",
        );
    }
    let Some(params) = query_params(query.as_deref()) else {
        return bad_parameter("The query string is not valid.");
    };
    let (mut file, mut cursor) = (None, None);
    for (name, value) in params {
        match name.as_str() {
            "file" if runs::valid_file_key(&value) => file = Some(value),
            "file" => return bad_parameter("file is a key that the run's events name."),
            "cursor" if runs::valid_cursor(&value) => cursor = Some(value),
            "cursor" => return bad_parameter("cursor is a cursor that this API returned."),
            _ => return bad_parameter("Unknown parameter: the parameters are file and cursor."),
        }
    }
    let Some(file) = file else {
        return bad_parameter("file is required: a key that the run's events name.");
    };
    // The run must exist: the output store answers empty for any key.
    if let Err(f) = runs::get(&dagster, &id).await {
        return failure(f);
    }
    match runs::output(&dagster, &id, &file, cursor.as_deref()).await {
        Ok(output) => axum::Json(output).into_response(),
        Err(f) => failure(f),
    }
}

async fn runs_cancel(State(state): State<AppState>, Path(id): Path<String>) -> Response {
    let dagster = match dagster(&state) {
        Ok(d) => d,
        Err(r) => return r,
    };
    if !runs::valid_run_id(&id) {
        return problem(
            StatusCode::NOT_FOUND,
            "run_not_found",
            "No run has this id.",
        );
    }
    let result = runs::cancel(&dagster, &id).await;
    let outcome = if result.is_ok() {
        "requested"
    } else {
        "failed"
    };
    runs::audit("run.cancel", LOCAL_PRINCIPAL, &json!(id), outcome);
    match result {
        Ok(run) => (StatusCode::ACCEPTED, axum::Json(run)).into_response(),
        Err(f) => failure(f),
    }
}
