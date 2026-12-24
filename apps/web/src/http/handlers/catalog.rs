//! The Catalog and Lineage pages: both show the Control Plane's
//! `GET /api/v1/catalog` (tables and table-level lineage), as a list and as
//! a graph, with the same error state as the Overview.

use super::control_plane;
use laravel::inertia::{self, Page, props};

pub async fn show() -> Page {
    page("Catalog").await
}

pub async fn lineage() -> Page {
    page("Lineage").await
}

async fn page(component: &str) -> Page {
    let (catalog, error, source) = control_plane::get("/api/v1/catalog").await;
    inertia::render(
        component,
        props! { catalog => catalog, error => error, source => source },
    )
}
