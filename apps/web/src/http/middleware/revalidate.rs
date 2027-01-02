//! Caching of the one built file whose name has no hash (ADR-0031).

use laravel::http::{Next, Request, Response, middleware};

/// What dbt's docs site imports (resources/js/dbt-docs.ts).
const MODULE: &str = "/build/dbt-docs.js";

/// The browser asks each time whether its copy is current. An old one would
/// name files that an update has replaced.
#[middleware]
pub async fn revalidate_dbt_docs_module(request: Request, next: Next) -> Response {
    let module = request.path() == MODULE;
    let response = next.run(request).await;
    if module {
        response.with_header("cache-control", "no-cache")
    } else {
        response
    }
}
