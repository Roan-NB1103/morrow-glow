use laravel::prelude::*;

use crate::http::handlers::{agent_audit, catalog, metrics, ontology, overview, runs, session};
use crate::http::middleware::require_sign_in;

pub fn routes(route: &mut Router) {
    route.get("/sign-in", session::create);
    route.post("/sign-in", session::store);
    route.middleware(require_sign_in).group(|route| {
        route.redirect("/", "/overview");
        route.post("/sign-out", session::destroy);
        route.get("/overview", overview::show);
        route.get("/catalog", catalog::show);
        route.get("/lineage", catalog::lineage);
        route.get("/metrics", metrics::show);
        route.get("/ontology", ontology::show);
        route.get("/runs", runs::show);
        route.post("/runs", runs::store);
        route.post("/runs/{run}/cancel", runs::cancel);
        route.get("/agent-audit", agent_audit::show);
    });

    route.fallback(async || laravel::abort(404));
}
