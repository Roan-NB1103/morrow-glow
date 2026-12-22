use laravel::inertia::{self, Props, props};
use laravel::prelude::*;

/// Props shared by every page.
pub struct HandleInertiaRequests;

impl inertia::Middleware for HandleInertiaRequests {
    async fn share(&self, _request: &Request) -> laravel::Result<Props> {
        Ok(props! {
            name => laravel::config().app.name.clone(),
        })
    }

    fn error_page(&self) -> Option<&str> {
        Some("Error")
    }
}
