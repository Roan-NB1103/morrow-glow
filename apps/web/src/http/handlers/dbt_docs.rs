//! The dbt docs site (ADR-0031), which opens in a tab of its own: the files
//! that the Control Plane reads, passed on to a signed-in browser. The page is
//! dbt's own application, so its headers keep it to this origin: no script,
//! data or frame from elsewhere, and nothing sent out.

use super::control_plane;
use laravel::http::{Streamed, client};
use laravel::prelude::*;
use laravel::stream::StreamExt;
use std::time::Duration;

/// How long one file may take (project choice; the largest is about 3 MB).
const FILE_TIMEOUT: Duration = Duration::from_secs(30);
/// DuckDB-WASM needs 'wasm-unsafe-eval' and a worker from a blob URL; the
/// page sets inline styles, not inline scripts (scripts/dbt_docs.py).
const POLICY: &str = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src blob:; \
     style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; \
     connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'";
const NOT_READY: &str = "The dbt docs are not ready yet. They are generated when morrow-glow starts and after each run: reload this page in a moment.";

pub async fn show(Params(file): Params<String>) -> Response {
    let url = format!(
        "{}/api/v1/dbt-docs?file={}",
        control_plane::control_plane_url().trim_end_matches('/'),
        control_plane::encode(&file)
    );
    let Ok(token) = crate::http::token::read() else {
        return (
            StatusCode::BAD_GATEWAY,
            "No access token for the Control Plane.",
        )
            .into_response();
    };
    let answer = client::get(&url)
        .timeout(FILE_TIMEOUT)
        .token(&token)
        .stream()
        .await;
    let answer = match answer {
        Ok(answer) if answer.status() == StatusCode::OK => answer,
        Ok(answer) if answer.status() == StatusCode::NOT_FOUND && file == "index.html" => {
            return (StatusCode::NOT_FOUND, NOT_READY).into_response();
        }
        Ok(answer)
            if [StatusCode::BAD_REQUEST, StatusCode::NOT_FOUND].contains(&answer.status()) =>
        {
            return (StatusCode::NOT_FOUND, "Not found.").into_response();
        }
        _ => {
            return (StatusCode::BAD_GATEWAY, "The Control Plane gave no answer.").into_response();
        }
    };
    let kind = answer
        .header("content-type")
        .unwrap_or("application/octet-stream")
        .to_owned();
    // The names in assets/ carry a hash of the content.
    let cache = if file.starts_with("assets/") {
        "private, max-age=31536000, immutable" // one year, as RFC 9111 caches take it
    } else {
        "no-store"
    };
    // An error on the way closes the response, so a cut file is not taken for
    // a whole one.
    Streamed::channel(async move |sender| {
        let mut chunks = std::pin::pin!(answer.chunks());
        while let Some(chunk) = chunks.next().await {
            sender.send(chunk?).await?;
        }
        Ok(())
    })
    .with_header("content-type", kind)
    .with_header("cache-control", cache)
    .with_header("content-security-policy", POLICY)
    .with_header("x-content-type-options", "nosniff")
    .with_header("referrer-policy", "no-referrer")
    .into_response()
}
