//! Reading the Control Plane's REST API for the page handlers. A failure
//! (no connection, an error status, invalid JSON) becomes an error message
//! for the page's error state, not an error response.

use laravel::http::client;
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
