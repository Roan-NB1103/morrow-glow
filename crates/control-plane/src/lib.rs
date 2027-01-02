//! Control Plane (`GRAND_DESIGN.md`, "Rust Control Plane (Axum)"): the
//! platform's read API for the UI and agents. This is the frame of the
//! application (roadmap "Re-plan 2026-12-22"): local demo mode only, served
//! on loopback. Every route but the health check needs the
//! per-install access token (`token`; ADR-0011, Local mode).
//!
//! A request whose `Host` header names a host that is not allowed is refused,
//! so a web page cannot reach the API through a DNS name that resolves to
//! loopback (DNS rebinding). Every response carries the headers of the OWASP
//! REST Security Cheat Sheet that apply to plain HTTP on loopback.

pub mod catalog;
mod config;
pub mod dbt_docs;
pub mod editor;
pub mod features;
mod http1;
pub mod objects;
pub mod ontology;
pub mod overview;
pub mod runs;
mod sigv4;
pub mod store;
pub mod token;

pub use config::{Command, Config, DEFAULT_HOSTS, default_listen, help, listen_addr, parse};
pub use store::{DbtSource, Sources, Store};
pub use token::Token;

use axum::Router;
use axum::body::{Body, Bytes};
use axum::extract::rejection::BytesRejection;
use axum::extract::{Path, State};
use axum::http::{HeaderValue, Request, StatusCode, header};
use axum::middleware::{self, Next};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post, put};
use editor::{MetricPath, ModelId};
use serde_json::{Value, json};
use std::collections::HashSet;
use std::future::Future;
use std::sync::Arc;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");
/// Every route; `openapi.json` describes exactly these paths.
pub const ROUTES: [&str; 27] = [
    "/api/v1/catalog",
    "/api/v1/dbt-docs",
    "/api/v1/features",
    "/api/v1/health",
    "/api/v1/metrics",
    "/api/v1/metrics/charts",
    "/api/v1/metrics/charts/{id}",
    "/api/v1/metrics/definitions/{name}",
    "/api/v1/metrics/query",
    "/api/v1/metrics/tables",
    "/api/v1/metrics/tables/{schema}/{name}",
    "/api/v1/metrics/values",
    "/api/v1/models",
    "/api/v1/models/draft",
    "/api/v1/models/{schema}/{name}",
    "/api/v1/ontology",
    "/api/v1/openapi.json",
    "/api/v1/overview",
    "/api/v1/pipelines",
    "/api/v1/pipelines/{name}",
    "/api/v1/query",
    "/api/v1/runs",
    "/api/v1/runs/{id}",
    "/api/v1/runs/{id}/cancel",
    "/api/v1/runs/{id}/events",
    "/api/v1/runs/{id}/output",
    "/api/v1/tables",
];
/// The only principal of the local mode: whoever holds the install's token.
pub const LOCAL_PRINCIPAL: &str = "local";
/// The largest JSON body that starts a run: a run request is a few dozen bytes
/// (project choice; the 413 answer names it).
pub const MAX_BODY_BYTES: usize = 4096;
/// `health` gives up after this long; below the 5 s timeout of the Compose
/// health checks that run it, so that Compose sees our message.
const PROBE_TIMEOUT: std::time::Duration = std::time::Duration::from_secs(3);
/// The status line of a healthy answer.
const OK_STATUS_LINE: &[u8] = b"HTTP/1.1 200";
/// `%` and two hexadecimal digits (RFC 3986 section 2.1).
const PERCENT_ESCAPE_BYTES: usize = 3;
pub const OPENAPI: &str = include_str!("openapi.json");

/// Headers on every response (OWASP REST Security Cheat Sheet, "Security
/// headers"; HSTS does not apply to plain HTTP on loopback).
pub const SECURITY_HEADERS: [(header::HeaderName, &str); 4] = [
    (header::CACHE_CONTROL, "no-store"),
    (header::CONTENT_SECURITY_POLICY, "frame-ancestors 'none'"),
    (header::X_CONTENT_TYPE_OPTIONS, "nosniff"),
    (header::X_FRAME_OPTIONS, "DENY"),
];

#[derive(Clone)]
struct AppState {
    allowed_hosts: Arc<Vec<String>>,
    token: Option<Arc<Token>>,
    dagster: Option<Arc<runs::Dagster>>,
    editor: Option<Arc<editor::Editor>>,
    /// Held while models are saved, deleted and loaded, and while a run is
    /// started: loading them reloads the code location, which would end a run
    /// that started in between.
    pipeline: Arc<tokio::sync::Mutex<()>>,
    /// Runs that were asked to stop and that the orchestrator cannot stop yet.
    canceling: Arc<std::sync::Mutex<HashSet<String>>>,
    store: Arc<Store>,
}

impl AppState {
    fn canceling(&self) -> std::sync::MutexGuard<'_, HashSet<String>> {
        self.canceling
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
    }

    /// Shows the run `id`, whose `status` is in `answer`, as canceling while
    /// this process still has to stop it.
    fn show_canceling(&self, id: &str, answer: &mut Value) {
        if runs::goes_on(answer["status"].as_str()) && self.canceling().contains(id) {
            answer["status"] = json!("canceling");
        }
    }
}

/// The answer of `work`, which goes on when the client disconnects: a change
/// must not stop halfway, without its audit line.
async fn detached(work: impl Future<Output = Response> + Send + 'static) -> Response {
    tokio::spawn(work).await.unwrap_or_else(|_| {
        problem(
            StatusCode::INTERNAL_SERVER_ERROR,
            "internal",
            "The request failed.",
        )
    })
}

pub fn router(config: &Config) -> Router {
    let state = AppState {
        allowed_hosts: Arc::new(config.allowed_hosts.clone()),
        token: config.token.clone().map(Arc::new),
        dagster: config.dagster.clone().map(Arc::new),
        editor: config.editor.clone().map(Arc::new),
        pipeline: Arc::default(),
        canceling: Arc::default(),
        store: Arc::new(Store::new(config.sources.clone())),
    };
    Router::new()
        .route(ROUTES[0], get(catalog))
        .route(ROUTES[1], get(dbt_docs_file))
        .route(ROUTES[2], get(features))
        .route(ROUTES[3], get(health))
        .route(ROUTES[4], get(metrics))
        .route(ROUTES[5], get(charts).post(charts_create))
        .route(ROUTES[6], put(charts_save).delete(charts_delete))
        .route(ROUTES[7], put(definitions_save).delete(definitions_delete))
        .route(ROUTES[8], post(metrics_query))
        .route(ROUTES[9], get(metric_tables))
        .route(
            ROUTES[10],
            get(meanings_propose)
                .put(meanings_save)
                .delete(meanings_delete),
        )
        .route(ROUTES[11], get(metrics_values))
        .route(ROUTES[12], get(models_list))
        .route(ROUTES[13], post(models_draft))
        .route(ROUTES[14], put(models_save).delete(models_delete))
        .route(ROUTES[15], get(ontology))
        .route(ROUTES[16], get(openapi))
        .route(ROUTES[17], get(overview))
        .route(ROUTES[18], get(pipelines))
        .route(ROUTES[19], put(pipelines_save).delete(pipelines_delete))
        .route(ROUTES[20], post(query))
        .route(ROUTES[21], get(runs_list).post(runs_launch))
        .route(ROUTES[22], get(runs_get))
        .route(ROUTES[23], post(runs_cancel))
        .route(ROUTES[24], get(runs_events))
        .route(ROUTES[25], get(runs_output))
        .route(ROUTES[26], get(tables))
        .fallback(not_found)
        .method_not_allowed_fallback(method_not_allowed)
        .layer(middleware::from_fn_with_state(state.clone(), guard))
        .with_state(state)
}

/// True when this process runs in a Docker or Podman container (their marker
/// files); `--container` is refused elsewhere.
pub fn in_container() -> bool {
    ["/.dockerenv", "/run/.containerenv"]
        .iter()
        .any(|marker| std::path::Path::new(marker).exists())
}

/// The `health` command: GET /api/v1/health on `addr` must answer 200.
pub fn probe(addr: std::net::SocketAddr, path: &str) -> Result<(), String> {
    use std::io::{Read, Write};
    let timeout = PROBE_TIMEOUT;
    let mut stream =
        std::net::TcpStream::connect_timeout(&addr, timeout).map_err(|e| format!("{addr}: {e}"))?;
    stream
        .set_read_timeout(Some(timeout))
        .map_err(|e| e.to_string())?;
    let request = format!("GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n");
    stream
        .write_all(request.as_bytes())
        .map_err(|e| e.to_string())?;
    let mut head = [0u8; OK_STATUS_LINE.len()];
    stream
        .read_exact(&mut head)
        .map_err(|e| format!("{addr}: {e}"))?;
    if head == OK_STATUS_LINE {
        Ok(())
    } else {
        Err(format!("{addr}: {}", String::from_utf8_lossy(&head)))
    }
}

/// Serves until `shutdown` completes. Refuses a listener that is not on
/// loopback, whatever the caller checked before; with `--container`, the
/// unspecified address is accepted too.
pub async fn serve(
    listener: tokio::net::TcpListener,
    config: Config,
    shutdown: impl Future<Output = ()> + Send + 'static,
) -> std::io::Result<()> {
    let local = listener.local_addr()?;
    if !(local.ip().is_loopback() || config.container && local.ip().is_unspecified()) {
        return Err(std::io::Error::other(format!(
            "{local} is not a loopback address"
        )));
    }
    axum::serve(listener, router(&config))
        .with_graceful_shutdown(shutdown)
        .await
}

/// An RFC 9457 problem; `code` is a stable, machine-readable extension.
pub fn problem(status: StatusCode, code: &str, detail: &str) -> Response {
    let body = json!({
        "type": "about:blank",
        "title": status.canonical_reason().unwrap_or("Error"),
        "status": status.as_u16(),
        "detail": detail,
        "code": code,
    });
    (
        status,
        [(header::CONTENT_TYPE, "application/problem+json")],
        body.to_string(),
    )
        .into_response()
}

async fn guard(State(state): State<AppState>, request: Request<Body>, next: Next) -> Response {
    let host = request
        .headers()
        .get(header::HOST)
        .and_then(|v| v.to_str().ok());
    let mut response = if !host.is_some_and(|host| host_allowed(host, &state.allowed_hosts)) {
        problem(
            StatusCode::FORBIDDEN,
            "host_not_allowed",
            "The Host header does not name a host that this server serves.",
        )
    } else if !authorized(&state, &request) {
        let mut response = problem(
            StatusCode::UNAUTHORIZED,
            "unauthorized",
            "This route needs the access token as `Authorization: Bearer <token>`.",
        );
        response.headers_mut().insert(
            header::WWW_AUTHENTICATE,
            HeaderValue::from_static("Bearer realm=\"morrow-glow\""),
        );
        response
    } else {
        next.run(request).await
    };
    for (name, value) in SECURITY_HEADERS {
        response
            .headers_mut()
            .insert(name, HeaderValue::from_static(value));
    }
    response
}

/// The health check is open (Compose and the `health` command probe it);
/// every other route needs the token, when the server has one.
fn authorized(state: &AppState, request: &Request<Body>) -> bool {
    let Some(token) = &state.token else {
        return true;
    };
    if request.uri().path() == config::HEALTH_PATH {
        return true;
    }
    request
        .headers()
        .get(header::AUTHORIZATION)
        .and_then(|v| v.to_str().ok())
        .and_then(Token::bearer)
        .is_some_and(|presented| token.matches(presented))
}

/// `host` is a Host header value: a name or a bracketed IPv6 address, then an
/// optional `:port`.
fn host_allowed(host: &str, allowed: &[String]) -> bool {
    let host = host.to_ascii_lowercase();
    let name = match host.strip_prefix('[') {
        Some(rest) => rest.split_once(']').map(|(ip, _)| format!("[{ip}]")),
        None => host.split(':').next().map(str::to_owned),
    };
    name.is_some_and(|name| allowed.contains(&name))
}

async fn health() -> Response {
    let body = json!({"status": "ok", "service": "control-plane", "mode": "local-demo", "version": VERSION});
    axum::Json(body).into_response()
}

async fn openapi() -> Response {
    ([(header::CONTENT_TYPE, "application/json")], OPENAPI).into_response()
}

async fn overview(State(state): State<AppState>) -> Response {
    from_snapshot(state, overview::overview).await
}

async fn catalog(State(state): State<AppState>) -> Response {
    from_snapshot(state, catalog::catalog).await
}

async fn dbt_docs_file(
    State(state): State<AppState>,
    axum::extract::RawQuery(query): axum::extract::RawQuery,
) -> Response {
    let file = match query_params(query.as_deref()) {
        Some(params) => match <[(String, String); 1]>::try_from(params) {
            Ok([(name, file)]) if name == "file" && dbt_docs::valid_file(&file) => file,
            _ => return bad_parameter("file is required: a file of the site, such as index.html."),
        },
        None => return bad_parameter("The query string is not valid."),
    };
    let store = Arc::clone(&state.store);
    let read = move || dbt_docs::read(store.sources().dbt_docs.as_deref(), &file);
    match tokio::task::spawn_blocking(read).await {
        Ok(Some((kind, bytes))) => ([(header::CONTENT_TYPE, kind)], bytes).into_response(),
        Ok(None) => problem(
            StatusCode::NOT_FOUND,
            "not_found",
            "The dbt docs have no such file, or are not generated yet.",
        ),
        Err(_) => problem(
            StatusCode::INTERNAL_SERVER_ERROR,
            "internal",
            "Reading the dbt docs failed.",
        ),
    }
}

async fn features(State(state): State<AppState>) -> Response {
    from_snapshot(state, features::features).await
}

async fn ontology(State(state): State<AppState>) -> Response {
    from_snapshot(state, ontology::ontology).await
}

/// Answers from the store's snapshot, read off the async runtime.
async fn from_snapshot(
    state: AppState,
    view: fn(&store::Sources, &store::Snapshot) -> Value,
) -> Response {
    let store = Arc::clone(&state.store);
    let result =
        tokio::task::spawn_blocking(move || view(store.sources(), &store.snapshot())).await;
    match result {
        Ok(body) => axum::Json(body).into_response(),
        Err(_) => problem(
            StatusCode::INTERNAL_SERVER_ERROR,
            "internal",
            "Reading the metadata failed.",
        ),
    }
}

async fn not_found() -> Response {
    problem(
        StatusCode::NOT_FOUND,
        "not_found",
        "No resource at this path.",
    )
}

async fn method_not_allowed() -> Response {
    problem(
        StatusCode::METHOD_NOT_ALLOWED,
        "method_not_allowed",
        "This path does not accept this method.",
    )
}

/// The orchestrator, or the answer that there is none.
fn dagster(state: &AppState) -> Result<Arc<runs::Dagster>, Response> {
    state.dagster.clone().ok_or_else(|| {
        problem(
            StatusCode::SERVICE_UNAVAILABLE,
            "orchestrator_not_configured",
            "This Control Plane has no orchestrator (--dagster-url).",
        )
    })
}

fn failure(failure: runs::Failure) -> Response {
    match failure {
        runs::Failure::NotFound => problem(
            StatusCode::NOT_FOUND,
            "run_not_found",
            "No run has this id.",
        ),
        runs::Failure::UnknownModel => problem(
            StatusCode::NOT_FOUND,
            "model_not_found",
            "The pipeline has no model of this schema and name. A model must be saved before it can run.",
        ),
        runs::Failure::Unavailable(detail) => problem(
            StatusCode::SERVICE_UNAVAILABLE,
            "orchestrator_unavailable",
            &detail,
        ),
        runs::Failure::Error(detail) => {
            problem(StatusCode::BAD_GATEWAY, "orchestrator_error", &detail)
        }
    }
}

async fn runs_list(
    State(state): State<AppState>,
    axum::extract::RawQuery(query): axum::extract::RawQuery,
) -> Response {
    let dagster = match dagster(&state) {
        Ok(d) => d,
        Err(r) => return r,
    };
    let mut limit = runs::DEFAULT_RUNS;
    let mut pipeline = None;
    for pair in query
        .as_deref()
        .unwrap_or("")
        .split('&')
        .filter(|p| !p.is_empty())
    {
        match pair.split_once('=') {
            Some(("limit", v)) => match v.parse::<u32>() {
                Ok(n) if (1..=runs::MAX_RUNS).contains(&n) => limit = n,
                _ => {
                    return problem(
                        StatusCode::BAD_REQUEST,
                        "invalid_parameter",
                        &format!("limit is 1 to {}.", runs::MAX_RUNS),
                    );
                }
            },
            Some(("pipeline", name))
                if editor::valid_name(name) && !runs::is_project_pipeline(name) =>
            {
                pipeline = Some(name);
            }
            Some(("pipeline", _)) => {
                return problem(
                    StatusCode::BAD_REQUEST,
                    "invalid_parameter",
                    "pipeline is the name of an own pipeline.",
                );
            }
            _ => {
                return problem(
                    StatusCode::BAD_REQUEST,
                    "invalid_parameter",
                    "The parameters are limit and pipeline.",
                );
            }
        }
    }
    match runs::list(&dagster, limit, pipeline).await {
        Ok(mut body) => {
            for run in body["runs"].as_array_mut().into_iter().flatten() {
                let id = run["id"].as_str().unwrap_or_default().to_owned();
                state.show_canceling(&id, run);
            }
            axum::Json(body).into_response()
        }
        Err(f) => failure(f),
    }
}

/// The fields of a JSON object of at most `max` bytes.
fn json_object(
    headers: &axum::http::HeaderMap,
    body: Result<Bytes, BytesRejection>,
    max: usize,
) -> Result<serde_json::Map<String, Value>, Response> {
    let json_type = headers
        .get(header::CONTENT_TYPE)
        .and_then(|v| v.to_str().ok())
        .is_some_and(|v| {
            v.split(';')
                .next()
                .is_some_and(|t| t.trim().eq_ignore_ascii_case("application/json"))
        });
    if !json_type {
        return Err(problem(
            StatusCode::UNSUPPORTED_MEDIA_TYPE,
            "unsupported_media_type",
            "The body is application/json.",
        ));
    }
    let too_large = || {
        problem(
            StatusCode::PAYLOAD_TOO_LARGE,
            "payload_too_large",
            &format!("The body has at most {max} bytes."),
        )
    };
    let body = match body {
        Ok(body) if body.len() <= max => body,
        Ok(_) => return Err(too_large()),
        // axum stops reading at its own limit of 2 MiB.
        Err(e) if e.status() == StatusCode::PAYLOAD_TOO_LARGE => return Err(too_large()),
        Err(_) => return Err(invalid_body("The body could not be read.")),
    };
    match serde_json::from_slice(&body) {
        Ok(Value::Object(fields)) => Ok(fields),
        _ => Err(invalid_body("The body is a JSON object.")),
    }
}

fn invalid_body(detail: &str) -> Response {
    problem(StatusCode::BAD_REQUEST, "invalid_body", detail)
}

fn model_rule() -> String {
    format!(
        "A model is in the schema {}, and its name has 1 to {} characters: a lower-case letter, then a-z 0-9 _.",
        editor::MODEL_SCHEMAS.join(" or "),
        editor::MAX_NAME_CHARS
    )
}

async fn runs_launch(
    State(state): State<AppState>,
    headers: axum::http::HeaderMap,
    body: Result<Bytes, BytesRejection>,
) -> Response {
    let dagster = match dagster(&state) {
        Ok(d) => d,
        Err(r) => return r,
    };
    let (mut key, mut model, mut pipeline) = (None, None, None);
    if !matches!(&body, Ok(b) if b.is_empty()) {
        let fields = match json_object(&headers, body, MAX_BODY_BYTES) {
            Ok(fields) => fields,
            Err(r) => return r,
        };
        for (name, value) in fields {
            match (name.as_str(), value) {
                ("idempotency_key" | "model" | "pipeline", Value::Null) => {}
                ("idempotency_key", Value::String(k)) if runs::valid_key(&k) => key = Some(k),
                ("idempotency_key", _) => {
                    return invalid_body(
                        "idempotency_key has 1 to 64 characters of A-Z a-z 0-9 - _.",
                    );
                }
                ("model", value) => match value.as_str().and_then(ModelId::parse) {
                    Some(m) => model = Some(m),
                    None => {
                        return invalid_body(&format!("model is schema.name. {}", model_rule()));
                    }
                },
                ("pipeline", Value::String(name)) if editor::valid_name(&name) => {
                    pipeline = Some(name);
                }
                ("pipeline", _) => return invalid_body("pipeline is the name of a pipeline."),
                _ => return invalid_body(&format!("Unknown field {name:?}.")),
            }
        }
    }
    let target = match (model, pipeline) {
        (Some(_), Some(_)) => {
            return invalid_body("A run is of a model or of a pipeline, not of both.");
        }
        (Some(model), None) => runs::Target::Model(model),
        (None, Some(name)) if name != runs::JOB => match own_target(&state, name).await {
            Ok(target) => target,
            Err(refused) => {
                // A repeated request gets its run, also when the pipeline has changed since.
                return match &key {
                    Some(key) => match runs::started_with(&dagster, key).await {
                        Ok(Some(run)) => run_answer(StatusCode::OK, run),
                        _ => refused,
                    },
                    None => refused,
                };
            }
        },
        _ => runs::Target::Everything,
    };
    detached(launch(state, dagster, key, target)).await
}

/// The tables that a run of this own pipeline builds now.
async fn own_target(state: &AppState, name: String) -> Result<runs::Target, Response> {
    let pipelines = editor(state)?.pipelines().await;
    let pipelines = pipelines.map_err(|f| editor_answer(Err(f)))?;
    let Some(pipeline) = pipelines.iter().find(|p| p["name"] == *name) else {
        return Err(no_pipeline());
    };
    if let Some(why) = pipeline["problem"].as_str() {
        return Err(problem(
            StatusCode::UNPROCESSABLE_ENTITY,
            "pipeline_problem",
            why,
        ));
    }
    let tables = pipeline["builds"].as_array().into_iter().flatten();
    let tables: Vec<String> = tables
        .filter_map(|t| t.as_str().map(str::to_owned))
        .collect();
    if tables.is_empty() {
        // An empty selection would be a run of everything.
        return Err(problem(
            StatusCode::BAD_GATEWAY,
            "editor_error",
            "the model editor named no table of this pipeline",
        ));
    }
    Ok(runs::Target::Own { name, tables })
}

fn no_pipeline() -> Response {
    problem(
        StatusCode::NOT_FOUND,
        "pipeline_not_found",
        "No pipeline has this name.",
    )
}

async fn launch(
    state: AppState,
    dagster: Arc<runs::Dagster>,
    key: Option<String>,
    target: runs::Target,
) -> Response {
    let (model, pipeline) = target.names();
    let _pipeline = state.pipeline.lock().await;
    match runs::launch_loaded(&dagster, key.as_deref(), &target, LOCAL_PRINCIPAL).await {
        Ok((run, started)) => {
            runs::audit(
                "run.launch",
                LOCAL_PRINCIPAL,
                &json!({"run_id": run["id"], "model": model, "pipeline": pipeline}),
                if started { "started" } else { "existing" },
            );
            let status = if started {
                StatusCode::CREATED
            } else {
                StatusCode::OK
            };
            run_answer(status, run)
        }
        Err(f) => {
            let subject = json!({"run_id": null, "model": model, "pipeline": pipeline});
            runs::audit("run.launch", LOCAL_PRINCIPAL, &subject, "failed");
            failure(f)
        }
    }
}

fn run_answer(status: StatusCode, run: Value) -> Response {
    let location = format!("/api/v1/runs/{}", run["id"].as_str().unwrap_or(""));
    let mut response = (status, axum::Json(run)).into_response();
    if let Ok(value) = HeaderValue::from_str(&location) {
        response.headers_mut().insert(header::LOCATION, value);
    }
    response
}

/// The model editor, or the answer that there is none.
fn editor(state: &AppState) -> Result<Arc<editor::Editor>, Response> {
    state.editor.clone().ok_or_else(|| {
        problem(
            StatusCode::SERVICE_UNAVAILABLE,
            "editor_not_configured",
            "This Control Plane has no model editor (--model-editor-url).",
        )
    })
}

fn editor_answer(answer: Result<Bytes, editor::Failure>) -> Response {
    match answer {
        Ok(body) => ([(header::CONTENT_TYPE, "application/json")], body).into_response(),
        Err(editor::Failure::Refused {
            status,
            code,
            detail,
        }) => problem(
            StatusCode::from_u16(status).unwrap_or(StatusCode::BAD_GATEWAY),
            &code,
            &detail,
        ),
        Err(editor::Failure::Unavailable(detail)) => problem(
            StatusCode::SERVICE_UNAVAILABLE,
            "editor_unavailable",
            &detail,
        ),
        Err(editor::Failure::Error(detail)) => {
            problem(StatusCode::BAD_GATEWAY, "editor_error", &detail)
        }
    }
}

/// The body `{"sql": text}`; with `keyed` it may also have `key`, whose value
/// the model editor checks.
fn sql(
    headers: &axum::http::HeaderMap,
    body: Result<Bytes, BytesRejection>,
    keyed: bool,
) -> Result<Value, Response> {
    let fields = json_object(headers, body, editor::MAX_BODY_BYTES)?;
    let known = |name: &String| name == "sql" || keyed && name == "key";
    match fields.get("sql") {
        Some(Value::String(sql)) if fields.keys().all(known) => {
            if sql.len() <= editor::MAX_SQL_BYTES {
                return Ok(Value::Object(fields));
            }
            Err(problem(
                StatusCode::UNPROCESSABLE_ENTITY,
                "invalid_sql",
                &format!("The SQL has more than {} bytes.", editor::MAX_SQL_BYTES),
            ))
        }
        _ => Err(invalid_body(if keyed {
            "The body is {\"sql\": text, \"key\": [names]}; key may be left out."
        } else {
            "The body is {\"sql\": text}."
        })),
    }
}

async fn query(
    State(state): State<AppState>,
    headers: axum::http::HeaderMap,
    body: Result<Bytes, BytesRejection>,
) -> Response {
    let editor = match editor(&state) {
        Ok(e) => e,
        Err(r) => return r,
    };
    match sql(&headers, body, false) {
        Ok(asked) => editor_answer(editor.query(&asked).await),
        Err(r) => r,
    }
}

async fn models_draft(
    State(state): State<AppState>,
    headers: axum::http::HeaderMap,
    body: Result<Bytes, BytesRejection>,
) -> Response {
    let editor = match editor(&state) {
        Ok(e) => e,
        Err(r) => return r,
    };
    // The model editor checks the fields.
    match json_object(&headers, body, editor::MAX_BODY_BYTES) {
        Ok(fields) => editor_answer(editor.draft(&Value::Object(fields)).await),
        Err(r) => r,
    }
}

async fn metrics(State(state): State<AppState>) -> Response {
    match editor(&state) {
        Ok(editor) => editor_answer(editor.metrics().await),
        Err(r) => r,
    }
}

async fn metrics_query(
    State(state): State<AppState>,
    headers: axum::http::HeaderMap,
    body: Result<Bytes, BytesRejection>,
) -> Response {
    let editor = match editor(&state) {
        Ok(e) => e,
        Err(r) => return r,
    };
    // The model editor checks the fields.
    match json_object(&headers, body, editor::MAX_BODY_BYTES) {
        Ok(fields) => editor_answer(editor.metric_query(&Value::Object(fields)).await),
        Err(r) => r,
    }
}

async fn metrics_values(
    State(state): State<AppState>,
    axum::extract::RawQuery(query): axum::extract::RawQuery,
) -> Response {
    let editor = match editor(&state) {
        Ok(e) => e,
        Err(r) => return r,
    };
    let dimension = query.as_deref().and_then(|q| q.strip_prefix("dimension="));
    match dimension {
        Some(d) if d.len() <= editor::MAX_DIMENSION_BYTES && !d.contains('&') => {
            editor_answer(editor.metric_values(d).await)
        }
        _ => bad_parameter("Ask for one dimension of a metric: ?dimension=schema.table.column."),
    }
}

async fn metrics_list(state: &AppState, path: MetricPath) -> Response {
    match editor(state) {
        Ok(editor) => editor_answer(editor.read_metrics(&path).await),
        Err(r) => r,
    }
}

async fn charts(State(state): State<AppState>) -> Response {
    metrics_list(&state, MetricPath::Charts).await
}

async fn metric_tables(State(state): State<AppState>) -> Response {
    metrics_list(&state, MetricPath::Tables).await
}

async fn meanings_propose(
    State(state): State<AppState>,
    Path((schema, name)): Path<(String, String)>,
) -> Response {
    match ModelId::new(&schema, &name) {
        Some(table) => metrics_list(&state, MetricPath::Table(table)).await,
        None => bad_parameter(&model_rule()),
    }
}

async fn meanings_save(
    State(state): State<AppState>,
    Path((schema, name)): Path<(String, String)>,
    headers: axum::http::HeaderMap,
    body: Result<Bytes, BytesRejection>,
) -> Response {
    match ModelId::new(&schema, &name) {
        Some(table) => save_metrics(state, MetricPath::Table(table), &headers, body).await,
        None => bad_parameter(&model_rule()),
    }
}

async fn meanings_delete(
    State(state): State<AppState>,
    Path((schema, name)): Path<(String, String)>,
) -> Response {
    match ModelId::new(&schema, &name) {
        Some(table) => change_metrics(state, MetricPath::Table(table), None).await,
        None => bad_parameter(&model_rule()),
    }
}

async fn definitions_save(
    State(state): State<AppState>,
    Path(name): Path<String>,
    headers: axum::http::HeaderMap,
    body: Result<Bytes, BytesRejection>,
) -> Response {
    match MetricPath::definition(name) {
        Some(path) => save_metrics(state, path, &headers, body).await,
        None => bad_parameter(&metric_rule()),
    }
}

async fn definitions_delete(State(state): State<AppState>, Path(name): Path<String>) -> Response {
    match MetricPath::definition(name) {
        Some(path) => change_metrics(state, path, None).await,
        None => bad_parameter(&metric_rule()),
    }
}

async fn charts_create(
    State(state): State<AppState>,
    headers: axum::http::HeaderMap,
    body: Result<Bytes, BytesRejection>,
) -> Response {
    save_metrics(state, MetricPath::Charts, &headers, body).await
}

async fn charts_save(
    State(state): State<AppState>,
    Path(id): Path<String>,
    headers: axum::http::HeaderMap,
    body: Result<Bytes, BytesRejection>,
) -> Response {
    match MetricPath::chart(id) {
        Some(path) => save_metrics(state, path, &headers, body).await,
        None => no_chart(),
    }
}

async fn charts_delete(State(state): State<AppState>, Path(id): Path<String>) -> Response {
    match MetricPath::chart(id) {
        Some(path) => change_metrics(state, path, None).await,
        None => no_chart(),
    }
}

fn no_chart() -> Response {
    problem(
        StatusCode::NOT_FOUND,
        "chart_not_found",
        "No chart has this id.",
    )
}

fn metric_rule() -> String {
    format!(
        "A metric's name has 1 to {} characters: a lower-case letter, then a-z 0-9 _.",
        editor::MAX_NAME_CHARS
    )
}

async fn save_metrics(
    state: AppState,
    path: MetricPath,
    headers: &axum::http::HeaderMap,
    body: Result<Bytes, BytesRejection>,
) -> Response {
    // The model editor checks the fields.
    match json_object(headers, body, editor::MAX_BODY_BYTES) {
        Ok(fields) => change_metrics(state, path, Some(Value::Object(fields))).await,
        Err(r) => r,
    }
}

/// Stores a table's meaning, a metric or a chart, or deletes it without `asked`.
/// The pipeline never sees these, so a run does not matter.
async fn change_metrics(state: AppState, path: MetricPath, asked: Option<Value>) -> Response {
    let editor = match editor(&state) {
        Ok(e) => e,
        Err(r) => return r,
    };
    detached(async move {
        let answer = match &asked {
            Some(asked) => editor.save_metrics(&path, asked).await,
            None => editor.delete_metrics(&path).await,
        };
        let outcome = match (&answer, &asked) {
            (Ok(_), Some(_)) => "saved",
            (Ok(_), None) => "deleted",
            (Err(editor::Failure::Refused { .. }), _) => "refused",
            (Err(_), _) => "unknown",
        };
        let (kind, name) = path.subject();
        let done = if asked.is_some() { "save" } else { "delete" };
        runs::audit(
            &format!("{kind}.{done}"),
            LOCAL_PRINCIPAL,
            &json!({kind: name}),
            outcome,
        );
        editor_answer(answer)
    })
    .await
}

async fn tables(State(state): State<AppState>) -> Response {
    match editor(&state) {
        Ok(editor) => editor_answer(editor.tables().await),
        Err(r) => r,
    }
}

async fn models_list(State(state): State<AppState>) -> Response {
    match editor(&state) {
        Ok(editor) => editor_answer(editor.models().await),
        Err(r) => r,
    }
}

async fn models_save(
    State(state): State<AppState>,
    Path((schema, name)): Path<(String, String)>,
    headers: axum::http::HeaderMap,
    body: Result<Bytes, BytesRejection>,
) -> Response {
    let Some(model) = ModelId::new(&schema, &name) else {
        return bad_parameter(&model_rule());
    };
    match sql(&headers, body, true) {
        Ok(asked) => change_model(state, model, Some(asked)).await,
        Err(r) => r,
    }
}

async fn models_delete(
    State(state): State<AppState>,
    Path((schema, name)): Path<(String, String)>,
) -> Response {
    let Some(model) = ModelId::new(&schema, &name) else {
        return problem(
            StatusCode::NOT_FOUND,
            "model_not_found",
            "No saved model has this schema and name.",
        );
    };
    change_model(state, model, None).await
}

/// Saves the SQL of `asked` as `model`, or deletes the model without one, and has
/// the orchestrator load the models.
async fn change_model(state: AppState, model: ModelId, asked: Option<Value>) -> Response {
    let (editor, dagster) = match (editor(&state), dagster(&state)) {
        (Ok(e), Ok(d)) => (e, d),
        (Err(r), _) | (_, Err(r)) => return r,
    };
    detached(async move {
        let _pipeline = state.pipeline.lock().await;
        let (event, done) = match asked {
            Some(_) => ("model.save", "saved"),
            None => ("model.delete", "deleted"),
        };
        let audit = |outcome: &str| {
            runs::audit(
                event,
                LOCAL_PRINCIPAL,
                &json!({"model": model.to_string()}),
                outcome,
            );
        };
        match runs::any_active(&dagster).await {
            Ok(false) => {}
            Ok(true) => {
                audit("refused");
                return problem(
                    StatusCode::CONFLICT,
                    "run_active",
                    "A pipeline run is queued or in progress, and changing a model would end it. Try again when it has ended.",
                );
            }
            Err(f) => {
                audit("refused");
                return failure(f);
            }
        }
        let answer = match &asked {
            Some(asked) => editor.save(&model, asked).await,
            None => editor.delete(&model).await,
        };
        if let Err(e) = &answer {
            audit(match e {
                editor::Failure::Refused { .. } => "refused",
                _ => "unknown",
            });
            return editor_answer(answer);
        }
        // The editor takes seconds: a schedule, a retry or a command may have
        // started a run meanwhile, which the load would end.
        let loaded = match runs::any_active(&dagster).await {
            Ok(false) => runs::load_models(&dagster).await,
            Ok(true) => Err(runs::Failure::Error("a run started meanwhile".to_owned())),
            Err(f) => Err(f),
        };
        match loaded {
            Ok(()) => {
                audit(done);
                editor_answer(answer)
            }
            Err(f) => {
                audit(&format!("{done}_not_loaded"));
                failure(not_loaded(f, &model, asked.is_some()))
            }
        }
    })
    .await
}

/// `f` with what was done before it.
fn not_loaded(f: runs::Failure, model: &ModelId, saved: bool) -> runs::Failure {
    let context = |reason: String| {
        let reason = reason.trim_end();
        if saved {
            format!(
                "{model} was saved, but the pipeline has not loaded it: {reason}. Run it or save it again to load it."
            )
        } else {
            format!(
                "{model} was deleted, but the pipeline has not loaded the change: {reason}. The next save or delete loads it."
            )
        }
    };
    match f {
        runs::Failure::Unavailable(reason) => runs::Failure::Unavailable(context(reason)),
        runs::Failure::Error(reason) => runs::Failure::Error(context(reason)),
        f => f,
    }
}

async fn pipelines(State(state): State<AppState>) -> Response {
    let dagster = match dagster(&state) {
        Ok(d) => d,
        Err(r) => return r,
    };
    let mut pipelines = match runs::pipelines(&dagster).await {
        Ok(pipelines) => pipelines,
        Err(f) => return failure(f),
    };
    // The project's pipelines are shown also when the own ones cannot be read.
    let mut warning = None;
    if let Some(editor) = &state.editor {
        match editor.pipelines().await {
            Ok(own) => pipelines.extend(own.iter().map(runs::own_pipeline)),
            Err(
                editor::Failure::Refused { detail: why, .. }
                | editor::Failure::Unavailable(why)
                | editor::Failure::Error(why),
            ) => warning = Some(format!("Your own pipelines could not be read: {why}")),
        }
    }
    axum::Json(json!({"pipelines": pipelines, "warning": warning})).into_response()
}

async fn pipelines_save(
    State(state): State<AppState>,
    Path(name): Path<String>,
    headers: axum::http::HeaderMap,
    body: Result<Bytes, BytesRejection>,
) -> Response {
    if !editor::valid_name(&name) {
        return bad_parameter(&format!(
            "A pipeline's name has 1 to {} characters: a lower-case letter, then a-z 0-9 _.",
            editor::MAX_NAME_CHARS
        ));
    }
    // The model editor checks the fields.
    match json_object(&headers, body, editor::MAX_BODY_BYTES) {
        Ok(fields) => change_pipeline(state, name, Some(Value::Object(fields))).await,
        Err(r) => r,
    }
}

async fn pipelines_delete(State(state): State<AppState>, Path(name): Path<String>) -> Response {
    if !editor::valid_name(&name) {
        return no_pipeline();
    }
    change_pipeline(state, name, None).await
}

/// Stores an own pipeline, or deletes it without `asked`. The orchestrator
/// has nothing to load: a run names its tables.
async fn change_pipeline(state: AppState, name: String, asked: Option<Value>) -> Response {
    if runs::is_project_pipeline(&name) {
        return problem(
            StatusCode::CONFLICT,
            "pipeline_name_taken",
            "The project has a pipeline of this name.",
        );
    }
    let editor = match editor(&state) {
        Ok(e) => e,
        Err(r) => return r,
    };
    detached(async move {
        let (event, done, answer) = match &asked {
            Some(asked) => (
                "pipeline.save",
                "saved",
                editor.save_pipeline(&name, asked).await,
            ),
            None => (
                "pipeline.delete",
                "deleted",
                editor.delete_pipeline(&name).await,
            ),
        };
        let outcome = match &answer {
            Ok(_) => done,
            Err(editor::Failure::Refused { .. }) => "refused",
            Err(_) => "unknown",
        };
        runs::audit(event, LOCAL_PRINCIPAL, &json!({"pipeline": name}), outcome);
        match answer {
            Ok(body) if asked.is_some() => match serde_json::from_slice(&body) {
                Ok(entry) => axum::Json(runs::own_pipeline(&entry)).into_response(),
                Err(_) => editor_answer(Err(editor::Failure::Error(
                    "the model editor sent no pipeline".to_owned(),
                ))),
            },
            answer => editor_answer(answer),
        }
    })
    .await
}

async fn runs_get(State(state): State<AppState>, Path(id): Path<String>) -> Response {
    let dagster = match dagster(&state) {
        Ok(d) => d,
        Err(r) => return r,
    };
    if !runs::valid_run_id(&id) {
        return problem(
            StatusCode::NOT_FOUND,
            "run_not_found",
            "No run has this id.",
        );
    }
    match runs::get(&dagster, &id).await {
        Ok(mut run) => {
            state.show_canceling(&id, &mut run);
            axum::Json(run).into_response()
        }
        Err(f) => failure(f),
    }
}

/// The query string's parameters, percent-decoded; None when one is not
/// valid percent-encoded UTF-8.
fn query_params(raw: Option<&str>) -> Option<Vec<(String, String)>> {
    fn decode(s: &str) -> Option<String> {
        let bytes = s.as_bytes();
        let mut out = Vec::with_capacity(bytes.len());
        let mut i = 0;
        while i < bytes.len() {
            match bytes[i] {
                b'%' => {
                    let hex =
                        std::str::from_utf8(bytes.get(i + 1..i + PERCENT_ESCAPE_BYTES)?).ok()?;
                    out.push(u8::from_str_radix(hex, 16).ok()?); // hexadecimal
                    i += PERCENT_ESCAPE_BYTES;
                }
                b'+' => {
                    out.push(b' ');
                    i += 1;
                }
                b => {
                    out.push(b);
                    i += 1;
                }
            }
        }
        String::from_utf8(out).ok()
    }
    raw.unwrap_or("")
        .split('&')
        .filter(|p| !p.is_empty())
        .map(|p| {
            let (k, v) = p.split_once('=').unwrap_or((p, ""));
            Some((decode(k)?, decode(v)?))
        })
        .collect()
}

fn bad_parameter(detail: &str) -> Response {
    problem(StatusCode::BAD_REQUEST, "invalid_parameter", detail)
}

async fn runs_events(
    State(state): State<AppState>,
    Path(id): Path<String>,
    axum::extract::RawQuery(query): axum::extract::RawQuery,
) -> Response {
    let dagster = match dagster(&state) {
        Ok(d) => d,
        Err(r) => return r,
    };
    if !runs::valid_run_id(&id) {
        return problem(
            StatusCode::NOT_FOUND,
            "run_not_found",
            "No run has this id.",
        );
    }
    let Some(params) = query_params(query.as_deref()) else {
        return bad_parameter("The query string is not valid.");
    };
    let (mut after, mut limit) = (None, runs::DEFAULT_EVENTS);
    for (name, value) in params {
        match name.as_str() {
            "after" if runs::valid_cursor(&value) => after = Some(value),
            "after" => return bad_parameter("after is a cursor that this API returned."),
            "limit" => match value.parse::<u64>() {
                Ok(n) if (1..=runs::MAX_EVENTS).contains(&n) => limit = n,
                _ => return bad_parameter(&format!("limit is 1 to {}.", runs::MAX_EVENTS)),
            },
            _ => return bad_parameter("Unknown parameter: the parameters are after and limit."),
        }
    }
    match runs::events(&dagster, &id, after.as_deref(), limit).await {
        Ok(mut events) => {
            state.show_canceling(&id, &mut events);
            axum::Json(events).into_response()
        }
        Err(f) => failure(f),
    }
}

async fn runs_output(
    State(state): State<AppState>,
    Path(id): Path<String>,
    axum::extract::RawQuery(query): axum::extract::RawQuery,
) -> Response {
    let dagster = match dagster(&state) {
        Ok(d) => d,
        Err(r) => return r,
    };
    if !runs::valid_run_id(&id) {
        return problem(
            StatusCode::NOT_FOUND,
            "run_not_found",
            "No run has this id.",
        );
    }
    let Some(params) = query_params(query.as_deref()) else {
        return bad_parameter("The query string is not valid.");
    };
    let (mut file, mut cursor) = (None, None);
    for (name, value) in params {
        match name.as_str() {
            "file" if runs::valid_file_key(&value) => file = Some(value),
            "file" => return bad_parameter("file is a key that the run's events name."),
            "cursor" if runs::valid_cursor(&value) => cursor = Some(value),
            "cursor" => return bad_parameter("cursor is a cursor that this API returned."),
            _ => return bad_parameter("Unknown parameter: the parameters are file and cursor."),
        }
    }
    let Some(file) = file else {
        return bad_parameter("file is required: a key that the run's events name.");
    };
    // The run must exist: the output store answers empty for any key.
    if let Err(f) = runs::get(&dagster, &id).await {
        return failure(f);
    }
    match runs::output(&dagster, &id, &file, cursor.as_deref()).await {
        Ok(output) => axum::Json(output).into_response(),
        Err(f) => failure(f),
    }
}

/// Stops the run as soon as the orchestrator can; the API shows it as
/// canceling meanwhile.
fn stop_later(state: &AppState, dagster: Arc<runs::Dagster>, id: &str) {
    if !state.canceling().insert(id.to_owned()) {
        return; // asked before
    }
    let (state, id) = (state.clone(), id.to_owned());
    tokio::spawn(async move {
        let stopped = runs::cancel_when_started(&dagster, &id).await;
        state.canceling().remove(&id);
        if !stopped {
            let subject = json!({"run_id": id});
            runs::audit("run.cancel", LOCAL_PRINCIPAL, &subject, "failed");
        }
    });
}

async fn runs_cancel(State(state): State<AppState>, Path(id): Path<String>) -> Response {
    let dagster = match dagster(&state) {
        Ok(d) => d,
        Err(r) => return r,
    };
    if !runs::valid_run_id(&id) {
        return problem(
            StatusCode::NOT_FOUND,
            "run_not_found",
            "No run has this id.",
        );
    }
    let result = runs::cancel(&dagster, &id).await;
    let outcome = if result.is_ok() {
        "requested"
    } else {
        "failed"
    };
    runs::audit(
        "run.cancel",
        LOCAL_PRINCIPAL,
        &json!({"run_id": id}),
        outcome,
    );
    match result {
        Ok(mut run) => {
            if runs::goes_on(run["status"].as_str()) {
                stop_later(&state, dagster, &id);
            }
            state.show_canceling(&id, &mut run);
            (StatusCode::ACCEPTED, axum::Json(run)).into_response()
        }
        Err(f) => failure(f),
    }
}
