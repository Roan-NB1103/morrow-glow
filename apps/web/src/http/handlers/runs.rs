//! The Runs page: pipeline runs of the orchestrator through the Control
//! Plane's runs API (roadmap re-plan 2026-12-24, A4). A person starts a run
//! of every asset, watches it (the page reloads the runs while one is queued
//! or running) and may cancel it.
//!
//! Every form carries an idempotency key that the server made when it
//! rendered the page, so a second click or a resubmitted form answers the
//! run the first one started instead of starting another (as Databricks Jobs'
//! `idempotency_token`).

use super::control_plane;
use laravel::inertia::{self, Page, props};
use laravel::prelude::*;
use laravel::validation::invalid;
use serde_json::json;

#[laravel::input]
#[validate(anyone)]
pub struct Launch {
    #[validate(required, max_length(64))]
    pub idempotency_key: String,
}

pub async fn show() -> Page {
    let (runs, error, source) = control_plane::get("/api/v1/runs?limit=25").await;
    let next_key = format!("ui-{}", laravel::str::uuid());
    inertia::render(
        "Runs",
        props! { runs => runs, error => error, source => source, next_key => next_key },
    )
}

pub async fn store(Valid(input): Valid<Launch>) -> laravel::Result<Redirect> {
    let key = input.idempotency_key;
    let well_formed = key.len() <= 64
        && !key.is_empty()
        && key
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_');
    if !well_formed {
        invalid!(idempotency_key => "The form is out of date: reload the page.");
    }
    let flash = match control_plane::post("/api/v1/runs", json!({ "idempotency_key": key })).await {
        Ok(run) => json!({ "kind": "started", "run": run["id"] }),
        Err(error) => json!({ "kind": "error", "message": error }),
    };
    inertia::flash("run", flash)?;
    Ok(Redirect::to("/runs"))
}

pub async fn cancel(Params(id): Params<String>) -> laravel::Result<Redirect> {
    let well_formed = id.len() == 36 && id.bytes().all(|b| b.is_ascii_hexdigit() || b == b'-');
    if !well_formed {
        return Err(laravel::abort(404));
    }
    let flash = match control_plane::post(&format!("/api/v1/runs/{id}/cancel"), json!({})).await {
        Ok(run) => json!({ "kind": "cancel", "run": run["id"] }),
        Err(error) => json!({ "kind": "error", "message": error }),
    };
    inertia::flash("run", flash)?;
    Ok(Redirect::to("/runs"))
}
