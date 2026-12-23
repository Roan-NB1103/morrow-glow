use laravel::prelude::*;

use crate::http::handlers::{catalog, overview};

pub fn routes(route: &mut Router) {
    route.redirect("/", "/overview");
    route.get("/overview", overview::show);
    route.get("/catalog", catalog::show);
    route.get("/lineage", catalog::lineage);

    route.fallback(async || laravel::abort(404));
}
