//! A run's detail page and its logs (A4): what the run did, as Dagster
//! recorded it (the events: steps, materializations, checks, failures) and
//! what its steps wrote (the raw output: dlt's and dbt's own lines). The page
//! reads both through two JSON routes that it polls while the run is active,
//! each from the cursor of its last answer, so it neither misses nor repeats
//! a line. The logs are for reading only: nothing here runs a command.

use super::control_plane;
use laravel::inertia::{self, Page, props};
use laravel::prelude::*;
use morrow_glow_defaults::{
    RUN_CURSOR_MAX_CHARS, RUN_EVENTS_DEFAULT_COUNT, RUN_EVENTS_MAX_COUNT, RUN_FILE_KEY_MAX_CHARS,
};
use serde_json::json;

#[laravel::query]
pub struct EventsQuery {
    after: Option<String>,
    limit: Option<u64>,
}

#[laravel::query]
pub struct OutputQuery {
    file: Option<String>,
    cursor: Option<String>,
}

fn token(text: &str, max: usize, extra: &[u8]) -> bool {
    (1..=max).contains(&text.len())
        && text
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || extra.contains(&b))
}

pub async fn show(Params(id): Params<String>) -> laravel::Result<Page> {
    control_plane::run_id(&id)?;
    let (run, error, source) = control_plane::get(&format!("/api/v1/runs/{id}")).await;
    Ok(inertia::render(
        "PipelineRun",
        props! { id => id, run => run, error => error, source => source },
    ))
}

pub(super) fn answer(result: Result<serde_json::Value, (StatusCode, String)>) -> Response {
    match result {
        Ok(value) => Json(value).into_response(),
        Err((status, message)) => (status, Json(json!({ "error": message }))).into_response(),
    }
}

/// Runs that the bar on every page looks through: far more than one person
/// starts while away from a page (project choice).
const ACTIVITY_RUNS: u32 = 10;

/// The newest runs, for the bar that every page shows (ActivityBar.tsx).
pub async fn activity() -> Response {
    answer(control_plane::fetch(&format!("/api/v1/runs?limit={ACTIVITY_RUNS}")).await)
}

pub async fn events(
    Params(id): Params<String>,
    Query(query): Query<EventsQuery>,
) -> laravel::Result<Response> {
    control_plane::run_id(&id)?;
    let mut path = format!(
        "/api/v1/runs/{id}/events?limit={}",
        query
            .limit
            .unwrap_or(RUN_EVENTS_DEFAULT_COUNT)
            .clamp(1, RUN_EVENTS_MAX_COUNT)
    );
    if let Some(after) = &query.after {
        if !token(after, RUN_CURSOR_MAX_CHARS, b"+/=:") {
            return Ok(answer(Err((
                StatusCode::BAD_REQUEST,
                "after is not a cursor".to_owned(),
            ))));
        }
        path.push_str(&format!("&after={}", control_plane::encode(after)));
    }
    Ok(answer(control_plane::fetch(&path).await))
}

pub async fn output(
    Params(id): Params<String>,
    Query(query): Query<OutputQuery>,
) -> laravel::Result<Response> {
    control_plane::run_id(&id)?;
    let Some(file) = query
        .file
        .as_deref()
        .filter(|f| token(f, RUN_FILE_KEY_MAX_CHARS, b"_-."))
    else {
        return Ok(answer(Err((
            StatusCode::BAD_REQUEST,
            "file is a key that the run's events name".to_owned(),
        ))));
    };
    let mut path = format!("/api/v1/runs/{id}/output?file={file}");
    if let Some(cursor) = &query.cursor {
        if !token(cursor, RUN_CURSOR_MAX_CHARS, b"+/=:") {
            return Ok(answer(Err((
                StatusCode::BAD_REQUEST,
                "cursor is not a cursor".to_owned(),
            ))));
        }
        path.push_str(&format!("&cursor={}", control_plane::encode(cursor)));
    }
    Ok(answer(control_plane::fetch(&path).await))
}

/// Cancels from the run's page and comes back to it.
pub async fn cancel(Params(id): Params<String>) -> laravel::Result<Redirect> {
    super::pipelines::request_cancel(&id).await?;
    Ok(Redirect::to(format!("/pipelines/runs/{id}")))
}
