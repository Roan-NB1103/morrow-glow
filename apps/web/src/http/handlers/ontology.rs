//! The Ontology page: the Control Plane's `GET /api/v1/ontology` (classes
//! and properties of the project's ontology, read through Open Ontologies).

use super::control_plane;
use laravel::inertia::{self, Page, props};

pub async fn show() -> Page {
    let (ontology, error, source) = control_plane::get("/api/v1/ontology").await;
    inertia::render(
        "Ontology",
        props! { ontology => ontology, error => error, source => source },
    )
}
