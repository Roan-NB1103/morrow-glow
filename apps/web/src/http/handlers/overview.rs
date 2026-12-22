//! The Overview page: the Control Plane's `GET /api/v1/overview`, passed to
//! the page as props. The page shows an error state when the Control Plane
//! cannot be reached or does not answer with JSON.

use laravel::http::client;
use laravel::inertia::{self, Page, props};

/// The Control Plane's base URL (`CONTROL_PLANE_URL`); loopback by default.
pub fn control_plane_url() -> String {
    std::env::var("CONTROL_PLANE_URL").unwrap_or_else(|_| "http://127.0.0.1:8090".to_owned())
}

pub async fn show() -> Page {
    let source = format!(
        "{}/api/v1/overview",
        control_plane_url().trim_end_matches('/')
    );
    let (overview, error) = match client::get(&source).await {
        Ok(response) if response.successful() => match response.json::<serde_json::Value>() {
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
    inertia::render(
        "Overview",
        props! { overview => overview, error => error, source => source },
    )
}
