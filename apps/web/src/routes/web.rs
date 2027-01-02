use laravel::http::middleware::Timeout;
use laravel::prelude::*;
use laravel::time::ToSpan;

use crate::http::handlers::{
    agent_audit, catalog, dbt_docs, editor, features, metrics, ontology, overview, pipelines,
    run_logs, session,
};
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
        route.get("/ontology", ontology::show);
        // Not /dbt-docs/: the page names its files relative to itself.
        route.redirect("/dbt-docs", "/dbt-docs/index.html");
        route.get("/dbt-docs/{*file}", dbt_docs::show);
        route.get("/pipelines/new-pipeline", pipelines::create);
        route.get("/pipelines/runs/{run}", run_logs::show);
        route.get("/pipelines/runs/{run}/events", run_logs::events);
        route.get("/pipelines/runs/{run}/output", run_logs::output);
        route.post("/pipelines/runs/{run}/cancel", run_logs::cancel);
        route.post("/runs/{run}/cancel", pipelines::cancel);
        // The framework stops a handler after 30 s; the editor's calls have
        // longer limits of their own (editor.rs), all below this one.
        route
            .middleware(Timeout::after(2.minutes()))
            .group(|route| {
                route.get("/editor", editor::show);
                route.post("/editor/query", editor::query);
                route.put("/editor/models/{schema}/{name}", editor::save);
                route.delete("/editor/models/{schema}/{name}", editor::delete);
                route.post("/editor/draft", editor::draft);
                route.post("/editor/runs", editor::start);
                route.get("/metrics", metrics::show);
                route.get("/metrics/explore/{metric}", metrics::explore);
                route.get("/metrics/define", metrics::create);
                route.get("/metrics/define/{metric}", metrics::edit);
                route.put("/metrics/definitions/{metric}", metrics::save_metric);
                route.delete("/metrics/definitions/{metric}", metrics::delete_metric);
                route.get("/metrics/tables", metrics::tables);
                route.get("/metrics/tables/{schema}/{name}", metrics::table);
                route.put("/metrics/tables/{schema}/{name}", metrics::save_table);
                route.delete("/metrics/tables/{schema}/{name}", metrics::delete_table);
                route.post("/metrics/charts", metrics::create_chart);
                route.get("/metrics/charts/{id}", metrics::chart);
                route.put("/metrics/charts/{id}", metrics::save_chart);
                route.delete("/metrics/charts/{id}", metrics::delete_chart);
                route.post("/metrics/query", metrics::query);
                route.get("/metrics/values", metrics::values);
                route.get("/pipelines", pipelines::show);
                route.get("/pipelines/{name}", pipelines::detail);
                route.put("/pipelines/{name}", pipelines::save);
                route.delete("/pipelines/{name}", pipelines::delete);
                route.post("/runs", pipelines::start);
            });
        route.get("/editor/runs/{run}", editor::run);
        route.get("/activity", run_logs::activity);
        route.get("/features", features::list);
        route.post("/activity/runs/{run}/cancel", editor::cancel);
        route.get("/agent-audit", agent_audit::show);
    });

    route.fallback(async || laravel::abort(404));
}
