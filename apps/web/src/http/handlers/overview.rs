//! The Overview page: the Control Plane's `GET /api/v1/overview`, passed to
//! the page as props. The page shows an error state when the Control Plane
//! cannot be reached or does not answer with JSON.

use super::control_plane;
use laravel::inertia::{self, Page, props};

pub async fn show() -> Page {
    let (overview, error, source) = control_plane::get("/api/v1/overview").await;
    inertia::render(
        "Overview",
        props! { overview => overview, error => error, source => source },
    )
}
