use laravel::Application;
use laravel::foundation::ApplicationBuilder;
use laravel::prelude::*;

use crate::{export, pages};

pub fn configure() -> ApplicationBuilder {
    Application::configure()
        .with_config(|config, _| config.app.name = "morrow-glow".to_owned())
        .with_commands(|commands, _| {
            commands.add::<export::Export>();
        })
        .with_routing(|routing, _| {
            routing.web(routes);
        })
}

pub fn create() -> Application {
    configure().create()
}

/// The language is the first part of every address: each page has one
/// address per language, which also works as a static file.
fn routes(route: &mut Router) {
    route.get("/", pages::root);
    route.get("/images/{name}", pages::picture);
    route.get("/brand/{name}", pages::brand);
    route.get("/brand/fonts/{name}", pages::font);
    route.get("/{language}", pages::home);
    route.get("/{language}/profile", pages::profile);
    route.get("/{language}/privacy", pages::privacy);
    route.get("/{language}/search.json", pages::search);
    route.get("/{language}/docs/{*page}", pages::page);
    route.fallback(async || laravel::abort(404)); // 404 Not Found
}
