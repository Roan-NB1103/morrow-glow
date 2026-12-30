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
//!
//! People also make pipelines of their own (ADR-0026): a page with the form,
//! and one page for each with its tables and runs.

use super::{control_plane, editor};
use laravel::http::client;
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
    /// An own pipeline; without it the retail daily load runs.
    pub pipeline: Option<String>,
}

/// What an own pipeline builds.
#[laravel::input]
pub struct Tables {
    pub tables: Vec<String>,
    pub include_upstream: bool,
    pub load_new_data: bool,
}

/// Runs the page lists; it says the number (project choice: a screen and a
/// half of rows, within the Control Plane's page of at most 100).
const RUNS_SHOWN: u32 = 25;

pub async fn show() -> Page {
    let (pipelines, pipelines_error, _) =
        control_plane::get_within("/api/v1/pipelines", editor::EDITOR_TIMEOUT).await;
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

/// The form for a new pipeline. Its path cannot be a pipeline's: a name has no hyphen.
pub async fn create() -> Page {
    let (tables, tables_error, _) =
        control_plane::get_within("/api/v1/tables", editor::EDITOR_TIMEOUT).await;
    let (pipelines, _, _) =
        control_plane::get_within("/api/v1/pipelines", editor::EDITOR_TIMEOUT).await;
    // The names that are taken: the form does not replace a pipeline.
    let taken: Vec<_> = pipelines
        .as_ref()
        .and_then(|l| l["pipelines"].as_array())
        .into_iter()
        .flatten()
        .map(|p| p["name"].clone())
        .collect();
    inertia::render(
        "PipelineNew",
        props! { tables => tables, tables_error => tables_error, taken => taken },
    )
}

/// One own pipeline with its tables and its runs.
pub async fn detail(Params(name): Params<String>) -> laravel::Result<Page> {
    if editor::check_name("pipeline", &name).is_err() {
        laravel::abort!(404);
    }
    let (list, list_error, source) =
        control_plane::get_within("/api/v1/pipelines", editor::EDITOR_TIMEOUT).await;
    let warning = list.as_ref().and_then(|l| l["warning"].as_str());
    let error = list_error.or(warning.map(str::to_owned));
    let own = list
        .as_ref()
        .and_then(|l| l["pipelines"].as_array())
        .and_then(|all| {
            all.iter()
                .find(|p| p["name"] == *name && p["custom"] == true)
                .cloned()
        });
    if own.is_none() && error.is_none() {
        laravel::abort!(404);
    }
    let path = format!("/api/v1/runs?limit={RUNS_SHOWN}&pipeline={name}");
    let (runs, runs_error, _) = control_plane::get(&path).await;
    let (tables, tables_error, _) =
        control_plane::get_within("/api/v1/tables", editor::EDITOR_TIMEOUT).await;
    Ok(inertia::render(
        "Pipeline",
        props! {
            pipeline_name => name,
            pipeline => own,
            runs => runs,
            runs_shown => RUNS_SHOWN,
            tables => tables,
            tables_error => tables_error,
            error => error.or(runs_error),
            source => source
        },
    ))
}

/// Saves an own pipeline; JSON for the page's own script, like the editor's routes.
pub async fn save(Params(name): Params<String>, Json(input): Json<Tables>) -> Response {
    if let Err(refused) = editor::check_name("pipeline", &name) {
        return refused;
    }
    let body = json!({
        "tables": input.tables,
        "include_upstream": input.include_upstream,
        "load_new_data": input.load_new_data,
    });
    editor::answer(
        control_plane::send(&format!("/api/v1/pipelines/{name}"), |url| {
            client::put(url).json(body).timeout(editor::EDITOR_TIMEOUT)
        })
        .await,
    )
}

pub async fn delete(Params(name): Params<String>) -> Response {
    if let Err(refused) = editor::check_name("pipeline", &name) {
        return refused;
    }
    editor::answer(
        control_plane::send(&format!("/api/v1/pipelines/{name}"), |url| {
            client::delete(url).timeout(editor::EDITOR_TIMEOUT)
        })
        .await,
    )
}

/// Starts a run of the retail daily load, or of an own pipeline, now.
pub async fn start(Valid(input): Valid<Start>) -> laravel::Result<Redirect> {
    let key = input.idempotency_key;
    if !well_formed_key(&key) {
        invalid!(idempotency_key => "The form is out of date: reload the page.");
    }
    let mut body = json!({ "idempotency_key": key });
    if let Some(pipeline) = input.pipeline {
        body["pipeline"] = json!(pipeline); // the Control Plane checks the name
    }
    let flash = match control_plane::post("/api/v1/runs", body).await {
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
