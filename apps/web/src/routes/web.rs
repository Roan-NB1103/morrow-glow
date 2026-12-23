use laravel::prelude::*;

use crate::http::handlers::{agent_audit, catalog, metrics, ontology, overview};

pub fn routes(route: &mut Router) {
    route.redirect("/", "/overview");
    route.get("/overview", overview::show);
    route.get("/catalog", catalog::show);
    route.get("/lineage", catalog::lineage);
    route.get("/metrics", metrics::show);
    route.get("/ontology", ontology::show);
    route.get("/agent-audit", agent_audit::show);

    route.fallback(async || laravel::abort(404));
}
