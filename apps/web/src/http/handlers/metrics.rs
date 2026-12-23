//! The Metrics page: the Control Plane's `GET /api/v1/metrics` (metric
//! definitions and their values per day and in total).

use super::control_plane;
use laravel::inertia::{self, Page, props};

pub async fn show() -> Page {
    let (metrics, error, source) = control_plane::get("/api/v1/metrics").await;
    inertia::render(
        "Metrics",
        props! { metrics => metrics, error => error, source => source },
    )
}
