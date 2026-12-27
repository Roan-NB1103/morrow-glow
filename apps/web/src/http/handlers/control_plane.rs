//! Reading the Control Plane's REST API for the page handlers. A failure
//! (no connection, an error status, invalid JSON) becomes an error message
//! for the page's error state, not an error response.

use laravel::http::client;
use laravel::prelude::StatusCode;
use serde_json::Value;

/// The Control Plane's base URL (`CONTROL_PLANE_URL`); loopback by default.
pub fn control_plane_url() -> String {
    std::env::var("CONTROL_PLANE_URL").unwrap_or_else(|_| "http://127.0.0.1:8090".to_owned())
}

/// The answer to `GET <base>/<path>`: the JSON value or an error message, and the URL read.
pub async fn get(path: &str) -> (Option<Value>, Option<String>, String) {
    let source = format!("{}{path}", control_plane_url().trim_end_matches('/'));
    let token = match crate::http::token::read() {
        Ok(token) => token,
        Err(error) => {
            return (
                None,
                Some(format!("no access token for the Control Plane: {error}")),
                source,
            );
        }
    };
    let (value, error) = match client::get(&source).token(&token).await {
        Ok(response) if response.successful() => match response.json::<Value>() {
            Ok(value) => (Some(value), None),
            Err(error) => (
                None,
                Some(format!("the Control Plane sent invalid JSON: {error}")),
            ),
        },
        Ok(response) => (
            None,
            Some(format!("the Control Plane answered {}", response.status())),
        ),
        Err(error) => (
            None,
            Some(format!("the Control Plane is not reachable: {error}")),
        ),
    };
    (value, error, source)
}

/// `POST <base>/<path>` with a JSON body: the answer's JSON value, or an
/// error message that names the Control Plane's problem detail.
pub async fn post(path: &str, body: Value) -> Result<Value, String> {
    let url = format!("{}{path}", control_plane_url().trim_end_matches('/'));
    let token = crate::http::token::read()
        .map_err(|error| format!("no access token for the Control Plane: {error}"))?;
    let response = client::post(&url)
        .token(&token)
        .json(body)
        .await
        .map_err(|error| format!("the Control Plane is not reachable: {error}"))?;
    let value = response.json::<Value>().ok();
    if response.successful() {
        return value.ok_or_else(|| "the Control Plane sent invalid JSON".to_owned());
    }
    let detail = value
        .as_ref()
        .and_then(|v| v.get("detail"))
        .and_then(Value::as_str)
        .unwrap_or("no detail");
    Err(format!(
        "the Control Plane answered {}: {detail}",
        response.status()
    ))
}

/// `GET <base>/<path>` for a JSON route that the browser polls: the JSON
/// value, or the status to answer with and an error message. A 400 or 404
/// from the Control Plane passes through; anything else is a 502.
pub async fn fetch(path: &str) -> Result<Value, (StatusCode, String)> {
    let url = format!("{}{path}", control_plane_url().trim_end_matches('/'));
    let token = crate::http::token::read().map_err(|error| {
        (
            StatusCode::BAD_GATEWAY,
            format!("no access token for the Control Plane: {error}"),
        )
    })?;
    let response = client::get(&url).token(&token).await.map_err(|error| {
        (
            StatusCode::BAD_GATEWAY,
            format!("the Control Plane is not reachable: {error}"),
        )
    })?;
    let value = response.json::<Value>().ok();
    if response.successful() {
        return value.ok_or_else(|| {
            (
                StatusCode::BAD_GATEWAY,
                "the Control Plane sent invalid JSON".to_owned(),
            )
        });
    }
    let status = response.status();
    let detail = value
        .as_ref()
        .and_then(|v| v.get("detail"))
        .and_then(Value::as_str)
        .unwrap_or("no detail")
        .to_owned();
    let passed = if status == StatusCode::NOT_FOUND || status == StatusCode::BAD_REQUEST {
        status
    } else {
        StatusCode::BAD_GATEWAY
    };
    Err((
        passed,
        format!("the Control Plane answered {status}: {detail}"),
    ))
}

/// Percent-encodes a query parameter's value (RFC 3986 unreserved bytes stay).
pub fn encode(value: &str) -> String {
    value
        .bytes()
        .map(|b| {
            if b.is_ascii_alphanumeric() || b"-._~".contains(&b) {
                (b as char).to_string()
            } else {
                format!("%{b:02X}")
            }
        })
        .collect()
}

/// A run ID as the Control Plane gives it, a UUID in canonical text; any
/// other path answers 404 without asking the Control Plane.
pub fn run_id(id: &str) -> laravel::Result<()> {
    let well_formed = id.len() == 36 // 32 hexadecimal digits and four hyphens
        && id.bytes().all(|b| b.is_ascii_hexdigit() || b == b'-');
    if well_formed {
        Ok(())
    } else {
        Err(laravel::abort(404))
    }
}
