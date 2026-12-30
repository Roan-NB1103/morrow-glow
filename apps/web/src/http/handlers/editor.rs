//! The model editor (ADR-0024): the page with the lists of models and tables,
//! and the JSON routes that its script calls to run a query, draft, save or
//! delete a model, and start and watch a run. The Control Plane checks and does the
//! work; its reason for a refusal goes to the page unchanged.
//!
//! Requests from other sites cannot use these routes: the framework's
//! `PreventRequestForgery` (in the `web` group) answers 403 to a POST, PUT or
//! DELETE that is neither marked same-origin by the browser nor carries the
//! session's token, and the session cookie is `SameSite=Strict` (app.rs).

use super::control_plane::{self, Problem};
use super::pipelines::well_formed_key;
use laravel::http::client;
use laravel::inertia::{self, Page, props};
use laravel::prelude::*;
use morrow_glow_defaults::{MODEL_NAME_MAX_CHARS, MODEL_SQL_MAX_BYTES};
use serde_json::{Value, json};
use std::time::Duration;

// How long each call may take. The Control Plane gives up on its own steps
// (crates/control-plane/src/http1.rs); every limit here is longer than the
// steps of its call together, so that the page never reports a failure for
// work that still goes on.

/// One exchange with the editor service: at most 40 s, the wait for another
/// request included. Lists and queries need this one.
pub const EDITOR_TIMEOUT: Duration = Duration::from_secs(50);

/// A save or a delete: the question whether a run is active (15 s), the
/// editor service (40 s) and the orchestrator loading the models (40 s).
const SAVE_TIMEOUT: Duration = Duration::from_secs(110);

/// Starting a run: exchanges of 15 s with the orchestrator, and once 40 s when
/// it has to load the models first.
const START_TIMEOUT: Duration = Duration::from_secs(115);

/// The refusals that the page explains to the person.
const PASSED: [StatusCode; 4] = [
    StatusCode::BAD_REQUEST,
    StatusCode::NOT_FOUND,
    StatusCode::CONFLICT,
    StatusCode::UNPROCESSABLE_ENTITY,
];

#[laravel::input]
pub struct Sql {
    pub sql: String,
}

/// A model to save; `key` names the columns that identify one row (ADR-0026).
#[laravel::input]
pub struct Model {
    pub sql: String,
    pub key: Option<Vec<String>>,
}

/// A Silver table to draft from a Bronze table; the rest is proposed.
#[laravel::input]
pub struct Draft {
    pub table: String,
}

#[laravel::input]
pub struct Run {
    pub idempotency_key: String,
    pub model: Option<String>,
    pub pipeline: Option<String>,
}

/// The page. A list that cannot be read is null and has its reason beside it:
/// the editor works without either.
pub async fn show() -> Page {
    let read = |path| async move {
        match control_plane::send(path, |url| client::get(url).timeout(EDITOR_TIMEOUT)).await {
            Ok(value) => (Some(value), None),
            Err(problem) => (None, Some(problem.message())),
        }
    };
    let ((models, error), (tables, tables_error)) =
        laravel::task::join!(read("/api/v1/models"), read("/api/v1/tables"));
    inertia::render(
        "Editor",
        props! {
            models => models,
            error => error,
            tables => tables,
            tables_error => tables_error,
        },
    )
}

pub fn answer(result: Result<Value, Problem>) -> Response {
    match result {
        Ok(value) => Json(value).into_response(),
        Err(problem) => (
            problem.status_for_page(&PASSED),
            Json(json!({ "error": problem.detail, "code": problem.code })),
        )
            .into_response(),
    }
}

pub fn refuse(code: &str, detail: String) -> Response {
    answer(Err(Problem {
        status: Some(StatusCode::UNPROCESSABLE_ENTITY),
        code: Some(code.to_owned()),
        detail,
    }))
}

fn check_sql(sql: &str) -> Result<(), Response> {
    if sql.len() as u64 > MODEL_SQL_MAX_BYTES {
        return Err(refuse(
            "invalid_sql",
            format!("The SQL has more than {MODEL_SQL_MAX_BYTES} bytes."),
        ));
    }
    Ok(())
}

/// The schemas that hold models; bronze holds loaded data (ADR-0024).
const MODEL_SCHEMAS: [&str; 2] = ["silver", "gold"];

/// A model's schema and name as the editor service accepts them. They become
/// part of the Control Plane's path, so nothing else is passed on.
fn check_model(schema: &str, name: &str) -> Result<(), Response> {
    if !MODEL_SCHEMAS.contains(&schema) {
        return Err(refuse(
            "invalid_schema",
            "A model is saved in silver or gold.".to_owned(),
        ));
    }
    check_name("model", name)
}

/// The name of a model or a pipeline (`what`).
pub fn check_name(what: &str, name: &str) -> Result<(), Response> {
    let well_formed = name.len() <= MODEL_NAME_MAX_CHARS
        && name.starts_with(|c: char| c.is_ascii_lowercase())
        && name
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_');
    if well_formed {
        return Ok(());
    }
    Err(refuse(
        "invalid_name",
        format!(
            "A {what}'s name starts with a lower-case letter, has only lower-case letters, digits \
             and _, and at most {MODEL_NAME_MAX_CHARS} characters."
        ),
    ))
}

pub async fn query(Json(input): Json<Sql>) -> Response {
    if let Err(refused) = check_sql(&input.sql) {
        return refused;
    }
    let body = json!({ "sql": input.sql });
    answer(
        control_plane::send("/api/v1/query", |url| {
            client::post(url).json(body).timeout(EDITOR_TIMEOUT)
        })
        .await,
    )
}

pub async fn draft(Json(input): Json<Draft>) -> Response {
    let body = json!({ "table": input.table });
    answer(
        control_plane::send("/api/v1/models/draft", |url| {
            client::post(url).json(body).timeout(EDITOR_TIMEOUT)
        })
        .await,
    )
}

pub async fn save(
    Params((schema, name)): Params<(String, String)>,
    Json(input): Json<Model>,
) -> Response {
    if let Err(refused) = check_model(&schema, &name).and_then(|()| check_sql(&input.sql)) {
        return refused;
    }
    let body = json!({ "sql": input.sql, "key": input.key });
    answer(
        control_plane::send(&format!("/api/v1/models/{schema}/{name}"), |url| {
            client::put(url).json(body).timeout(SAVE_TIMEOUT)
        })
        .await,
    )
}

pub async fn delete(Params((schema, name)): Params<(String, String)>) -> Response {
    if let Err(refused) = check_model(&schema, &name) {
        return refused;
    }
    answer(
        control_plane::send(&format!("/api/v1/models/{schema}/{name}"), |url| {
            client::delete(url).timeout(SAVE_TIMEOUT)
        })
        .await,
    )
}

/// Starts a run of one model ("gold.orders") or of an own pipeline, or of the
/// whole project pipeline without either.
pub async fn start(Json(input): Json<Run>) -> Response {
    if !well_formed_key(&input.idempotency_key) {
        return refuse(
            "invalid_idempotency_key",
            "The idempotency key is malformed: reload the page.".to_owned(),
        );
    }
    let mut body = json!({ "idempotency_key": input.idempotency_key });
    if let Some(model) = input.model {
        let (schema, name) = model.split_once('.').unwrap_or(("", &model));
        if let Err(refused) = check_model(schema, name) {
            return refused;
        }
        body["model"] = json!(model);
    }
    if let Some(pipeline) = input.pipeline {
        if let Err(refused) = check_name("pipeline", &pipeline) {
            return refused;
        }
        body["pipeline"] = json!(pipeline);
    }
    answer(
        control_plane::send("/api/v1/runs", |url| {
            client::post(url).json(body).timeout(START_TIMEOUT)
        })
        .await,
    )
}

pub async fn run(Params(id): Params<String>) -> laravel::Result<Response> {
    control_plane::run_id(&id)?;
    Ok(answer(
        control_plane::send(&format!("/api/v1/runs/{id}"), client::get).await,
    ))
}

/// Asks for the run to stop. The answer is the run as it is then.
pub async fn cancel(Params(id): Params<String>) -> laravel::Result<Response> {
    control_plane::run_id(&id)?;
    Ok(answer(
        control_plane::send(&format!("/api/v1/runs/{id}/cancel"), |url| {
            client::post(url).json(json!({}))
        })
        .await,
    ))
}
