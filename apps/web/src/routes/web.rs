use laravel::prelude::*;

use crate::http::handlers::overview;

pub fn routes(route: &mut Router) {
    route.redirect("/", "/overview");
    route.get("/overview", overview::show);

    route.fallback(async || laravel::abort(404));
}
