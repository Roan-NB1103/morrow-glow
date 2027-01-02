use laravel::foundation::ApplicationBuilder;
use laravel::http::middleware::{ConvertEmptyStringsToNull, TrimStrings};
use laravel::{Application, inertia};

use crate::http::middleware::{
    HandleInertiaRequests, loopback_hosts_only, revalidate_dbt_docs_module, served_hosts,
};
use crate::routes;

/// The values of a filter, in a question, a chart or a metric.
const FILTER_VALUES: &str = "filters.*.values.*";

pub fn configure() -> ApplicationBuilder {
    Application::configure()
        .with_config(|config, env| {
            // Page titles carry the product's name, not the framework's default.
            config.app.name = env
                .get("APP_NAME")
                .unwrap_or_else(|| "morrow-glow".to_owned());
            // The session cookie is never sent on a request that another site
            // starts (threat model D007, option L2), and scripts cannot read it.
            config.session.same_site = laravel::cookie::SameSite::Strict;
            config.session.http_only = true;
            crate::http::token::configure(env.get("CONTROL_PLANE_TOKEN_FILE"));
            let container = env.get::<String>("WEB_CONTAINER").as_deref() == Some("true");
            if let Err(reason) = crate::server::check_host(&config.server.host, container) {
                refuse(&reason);
            }
            if let Some(path) = env.get::<String>("APP_KEY_FILE") {
                match crate::server::read_key(&path) {
                    Ok(key) => config.app.key = Some(key),
                    Err(reason) => refuse(&reason),
                }
            }
        })
        .with_routing(|routing, _| {
            routing.web(routes::web::routes).health("/up");
        })
        .with_middleware(|middleware, _| {
            middleware.prepend(revalidate_dbt_docs_module);
            middleware.prepend(loopback_hosts_only);
            // SQL is saved as it was written, and its line numbers must hold.
            // A filter's value is compared with the data as it is.
            middleware.replace(TrimStrings::except(["sql", FILTER_VALUES]));
            // An empty text and "no value" are different questions there, and
            // a metric's description may be empty.
            middleware.replace(ConvertEmptyStringsToNull::except([
                "description",
                FILTER_VALUES,
            ]));
            // In the container (not the `local` environment) the framework
            // checks hosts too, by default only APP_URL's: give it the same list.
            middleware.trust_hosts(served_hosts(
                &std::env::var("WEB_ALLOWED_HOSTS").unwrap_or_default(),
            ));
            middleware.web(|web| {
                web.append(inertia::middleware(HandleInertiaRequests));
            });
        })
}

pub fn create() -> Application {
    configure().create()
}

/// Stops before serving: the configuration would break a local-mode rule.
fn refuse(reason: &str) -> ! {
    eprintln!("error: {reason}");
    std::process::exit(2) // a usage error, as the Control Plane's EXIT_USAGE
}
