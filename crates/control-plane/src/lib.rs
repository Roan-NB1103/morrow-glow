//! Control Plane (`GRAND_DESIGN.md`, "Rust Control Plane (Axum)"): the
//! platform's read API for the UI and agents. This is the frame of the
//! application (roadmap "Re-plan 2026-12-22"): local demo mode only, read
//! only, served on loopback, without sign-in (ADR-0011 comes later).

mod config;

pub use config::{Command, Config, DEFAULT_LISTEN, help, listen_addr, parse};

use axum::Router;
use axum::http::{StatusCode, header};
use axum::response::{IntoResponse, Response};
use axum::routing::get;
use serde_json::json;
use std::future::Future;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");

pub fn router(_config: &Config) -> Router {
    Router::new()
        .route("/api/v1/health", get(health))
        .fallback(not_found)
}

/// Serves until `shutdown` completes. Refuses a listener that is not on
/// loopback, whatever the caller checked before.
pub async fn serve(
    listener: tokio::net::TcpListener,
    config: Config,
    shutdown: impl Future<Output = ()> + Send + 'static,
) -> std::io::Result<()> {
    let local = listener.local_addr()?;
    if !local.ip().is_loopback() {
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

async fn health() -> Response {
    let body = json!({"status": "ok", "service": "control-plane", "mode": "local-demo", "version": VERSION});
    axum::Json(body).into_response()
}

async fn not_found() -> Response {
    problem(
        StatusCode::NOT_FOUND,
        "not_found",
        "No resource at this path.",
    )
}
