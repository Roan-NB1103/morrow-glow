//! Reading the Control Plane's REST API for the page handlers. A failure
//! (no connection, an error status, invalid JSON) becomes an error message
//! for the page's error state, not an error response.

use laravel::http::client;
use laravel::prelude::StatusCode;
use serde_json::Value;
use std::time::Duration;

/// How long a page waits for one answer (project choice, laravel-rust's own default).
const READ_TIMEOUT: Duration = Duration::from_secs(30);

/// The Control Plane's base URL (`CONTROL_PLANE_URL`); loopback by default.
pub fn control_plane_url() -> String {
    std::env::var("CONTROL_PLANE_URL").unwrap_or_else(|_| "http://127.0.0.1:8090".to_owned())
}

/// The answer to `GET <base>/<path>`: the JSON value or an error message, and the URL read.
pub async fn get(path: &str) -> (Option<Value>, Option<String>, String) {
    get_within(path, READ_TIMEOUT).await
}

/// `get` for an answer that can take longer.
pub async fn get_within(path: &str, limit: Duration) -> (Option<Value>, Option<String>, String) {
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
    let (value, error) = match client::get(&source).timeout(limit).token(&token).await {
        Ok(response) if response.successful() => match response.json::<Value>() {
            Ok(value) => (Some(value), None),
            Err(error) => (
                None,
                Some(format!("the Control Plane sent invalid JSON: {error}")),
            ),
        },
        Ok(response) => {
            let status = response.status();
            let problem = response.json::<Value>().ok();
            let detail = problem.as_ref().and_then(|p| p["detail"].as_str());
            (
                None,
                Some(match detail {
                    Some(detail) => format!("the Control Plane answered {status}: {detail}"),
                    None => format!("the Control Plane answered {status}"),
                }),
            )
        }
        Err(error) => (
            None,
            Some(format!("the Control Plane is not reachable: {error}")),
        ),
    };
    (value, error, source)
}

/// Why a request brought no answer to use.
pub struct Problem {
    /// The Control Plane's error status; none when it sent no usable answer.
    pub status: Option<StatusCode>,
    /// The problem's `code`, for example `invalid_sql`.
    pub code: Option<String>,
    pub detail: String,
}

impl Problem {
    fn no_answer(detail: String) -> Self {
        Self {
            status: None,
            code: None,
            detail,
        }
    }

    /// The problem as one line that names the Control Plane and its status.
    pub fn message(self) -> String {
        match self.status {
            Some(status) => format!("the Control Plane answered {status}: {}", self.detail),
            None => self.detail,
        }
    }

    /// The status for the page's script: the Control Plane's own when it is
    /// one of `passed`, else 502.
    pub fn status_for_page(&self, passed: &[StatusCode]) -> StatusCode {
        self.status
            .filter(|status| passed.contains(status))
            .unwrap_or(StatusCode::BAD_GATEWAY)
    }
}

/// Sends a request built by `build` from the full URL of `path`, with the
/// access token.
pub async fn send(
    path: &str,
    build: impl FnOnce(String) -> client::PendingRequest,
) -> Result<Value, Problem> {
    let url = format!("{}{path}", control_plane_url().trim_end_matches('/'));
    let token = crate::http::token::read().map_err(|error| {
        Problem::no_answer(format!("no access token for the Control Plane: {error}"))
    })?;
    let response = build(url).token(&token).await.map_err(|error| {
        Problem::no_answer(format!("the Control Plane is not reachable: {error}"))
    })?;
    let value = response.json::<Value>().ok();
    if response.successful() {
        return value
            .ok_or_else(|| Problem::no_answer("the Control Plane sent invalid JSON".to_owned()));
    }
    let text = |field: &str| {
        value
            .as_ref()
            .and_then(|v| v.get(field))
            .and_then(Value::as_str)
            .map(str::to_owned)
    };
    Err(Problem {
        status: Some(response.status()),
        code: text("code"),
        detail: text("detail").unwrap_or_else(|| "no detail".to_owned()),
    })
}

/// `POST <base>/<path>` with a JSON body: the answer's JSON value, or an
/// error message that names the Control Plane's problem detail.
pub async fn post(path: &str, body: Value) -> Result<Value, String> {
    send(path, |url| client::post(url).json(body))
        .await
        .map_err(Problem::message)
}

/// `GET <base>/<path>` for a JSON route that the browser polls: the JSON
/// value, or the status to answer with and an error message. A 400 or 404
/// from the Control Plane passes through; anything else is a 502.
pub async fn fetch(path: &str) -> Result<Value, (StatusCode, String)> {
    send(path, client::get).await.map_err(|problem| {
        let status = problem.status_for_page(&[StatusCode::BAD_REQUEST, StatusCode::NOT_FOUND]);
        (status, problem.message())
    })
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
