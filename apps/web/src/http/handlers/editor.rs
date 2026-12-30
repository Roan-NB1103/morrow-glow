//! The SQL editor (ADR-0024): the page with the list of models, and the JSON
//! routes that its script calls to run a query, save or delete a model, and
//! start and watch a run. The Control Plane checks and does the work; its
//! reason for a refusal goes to the page unchanged.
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

/// How long a query or a save may take: the editor service answers within
/// 15 s and serves one request at a time, and a save also reloads the models
/// (about 6 s, ADR-0024), so this leaves room for one request before it.
const EDITOR_TIMEOUT: Duration = Duration::from_secs(60);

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

#[laravel::input]
pub struct Run {
    pub idempotency_key: String,
    pub model: Option<String>,
}

pub async fn show() -> Page {
    let (models, error, source) = control_plane::get("/api/v1/models").await;
    inertia::render(
        "Editor",
        props! { models => models, error => error, source => source },
    )
}

fn answer(result: Result<Value, Problem>) -> Response {
    match result {
        Ok(value) => Json(value).into_response(),
        Err(problem) => (
            problem.status_for_page(&PASSED),
            Json(json!({ "error": problem.detail, "code": problem.code })),
        )
            .into_response(),
    }
}

fn refuse(code: &str, detail: String) -> Response {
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

/// A model's name as the editor service accepts it. It becomes part of the
/// Control Plane's path, so nothing else is passed on.
fn check_name(name: &str) -> Result<(), Response> {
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
            "A model's name starts with a lower-case letter, has only lower-case letters, digits \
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

pub async fn save(Params(name): Params<String>, Json(input): Json<Sql>) -> Response {
    if let Err(refused) = check_name(&name).and_then(|()| check_sql(&input.sql)) {
        return refused;
    }
    let body = json!({ "sql": input.sql });
    answer(
        control_plane::send(&format!("/api/v1/models/{name}"), |url| {
            client::put(url).json(body).timeout(EDITOR_TIMEOUT)
        })
        .await,
    )
}

pub async fn delete(Params(name): Params<String>) -> Response {
    if let Err(refused) = check_name(&name) {
        return refused;
    }
    answer(
        control_plane::send(&format!("/api/v1/models/{name}"), |url| {
            client::delete(url).timeout(EDITOR_TIMEOUT)
        })
        .await,
    )
}

/// Starts a run of one model, or of the whole pipeline without `model`.
pub async fn start(Json(input): Json<Run>) -> Response {
    if !well_formed_key(&input.idempotency_key) {
        return refuse(
            "invalid_idempotency_key",
            "The idempotency key is malformed: reload the page.".to_owned(),
        );
    }
    let mut body = json!({ "idempotency_key": input.idempotency_key });
    if let Some(model) = input.model {
        if let Err(refused) = check_name(&model) {
            return refused;
        }
        body["model"] = json!(model);
    }
    answer(control_plane::send("/api/v1/runs", |url| client::post(url).json(body)).await)
}

pub async fn run(Params(id): Params<String>) -> laravel::Result<Response> {
    control_plane::run_id(&id)?;
    Ok(answer(
        control_plane::send(&format!("/api/v1/runs/{id}"), client::get).await,
    ))
}
