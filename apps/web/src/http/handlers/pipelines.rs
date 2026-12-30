//! The Pipelines page (roadmap re-plan 2026-12-24, A4): the platform's
//! pipelines with their schedules, and the newest runs of every pipeline,
//! through the Control Plane's pipelines and runs APIs. Runs normally start
//! on their schedule; a person may start the retail daily load at once (after
//! changing a model, or once a failure is repaired), watch it (the page
//! reloads the runs while one is queued or running) and cancel it.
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

// `max_length` takes only a literal; the build stops here if it is no longer
// config/defaults.env's MG_IDEMPOTENCY_KEY_MAX_CHARS.
const _: () = assert!(morrow_glow_defaults::IDEMPOTENCY_KEY_MAX_CHARS == 64);

#[laravel::input]
#[validate(anyone)]
pub struct Start {
    #[validate(required, max_length(64))] // MG_IDEMPOTENCY_KEY_MAX_CHARS, checked above
    pub idempotency_key: String,
}

/// Runs the page lists; it says the number (project choice: a screen and a
/// half of rows, within the Control Plane's page of at most 100).
const RUNS_SHOWN: u32 = 25;

pub async fn show() -> Page {
    let (pipelines, pipelines_error, _) = control_plane::get("/api/v1/pipelines").await;
    let (runs, runs_error, source) =
        control_plane::get(&format!("/api/v1/runs?limit={RUNS_SHOWN}")).await;
    let next_key = format!("ui-{}", laravel::str::uuid());
    inertia::render(
        "Pipelines",
        props! {
            pipelines => pipelines,
            runs => runs,
            runs_shown => RUNS_SHOWN,
            error => runs_error.or(pipelines_error),
            source => source,
            next_key => next_key
        },
    )
}

/// An idempotency key as the Control Plane accepts it.
pub fn well_formed_key(key: &str) -> bool {
    (1..=morrow_glow_defaults::IDEMPOTENCY_KEY_MAX_CHARS).contains(&key.len())
        && key
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
}

/// Starts a run of the retail daily load now.
pub async fn start(Valid(input): Valid<Start>) -> laravel::Result<Redirect> {
    let key = input.idempotency_key;
    if !well_formed_key(&key) {
        invalid!(idempotency_key => "The form is out of date: reload the page.");
    }
    let flash = match control_plane::post("/api/v1/runs", json!({ "idempotency_key": key })).await {
        Ok(run) => {
            json!({ "kind": "started", "run": run["id"], "pipeline": run["pipeline"]["title"] })
        }
        Err(error) => json!({ "kind": "error", "message": error }),
    };
    inertia::flash("run", flash)?;
    Ok(Redirect::to("/pipelines"))
}

pub async fn cancel(Params(id): Params<String>) -> laravel::Result<Redirect> {
    request_cancel(&id).await?;
    Ok(Redirect::to("/pipelines"))
}

/// Asks the Control Plane to stop the run and flashes what it answered.
pub async fn request_cancel(id: &str) -> laravel::Result<()> {
    control_plane::run_id(id)?;
    let flash = match control_plane::post(&format!("/api/v1/runs/{id}/cancel"), json!({})).await {
        Ok(run) => json!({ "kind": "cancel", "run": run["id"] }),
        Err(error) => json!({ "kind": "error", "message": error }),
    };
    inertia::flash("run", flash)?;
    Ok(())
}
