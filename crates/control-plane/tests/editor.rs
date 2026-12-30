//! The query and models API against a fake model editor and a fake
//! orchestrator (demo/dbt/editor/server.py; Dagster's GraphQL).

mod common;

use common::fake::{self, call, call_at, closed_url, config, start};
use morrow_glow_control_plane::{OPENAPI, editor};
use serde_json::{Value, json};
use std::sync::{Arc, Mutex};
use std::time::Duration;

const JSON: &str = "application/json";
const SQL: &str = r#"{"sql":"select 1 as a"}"#;
const MODEL: &str = "/api/v1/models/gold/orders";
/// Another table with the same name.
const SAME_NAME: &str = "/api/v1/models/silver/orders";

type Log = Arc<Mutex<Vec<String>>>;

fn tables() -> Value {
    json!({"tables": [
        {"schema": "silver", "name": "calendar", "kind": "model", "columns": [{"name": "day", "type": "DATE"}]},
        {"schema": "silver", "name": "orders", "kind": "model", "columns": []},
        {"schema": "gold", "name": "orders", "kind": "saved", "columns": null},
        {"schema": "bronze", "name": "orders", "kind": "source", "columns": []},
    ]})
}

fn models() -> Value {
    json!({"models": [
        {"schema": "silver", "name": "orders", "custom": false, "sql": "select 1", "depends_on": [], "problem": null},
        {"schema": "gold", "name": "orders", "custom": true, "sql": "select * from gone", "depends_on": ["gold.gone"], "problem": "gold.gone is not declared."},
    ]})
}

/// What a query and a save both answer.
fn result() -> Value {
    json!({
        "columns": [{"name": "a", "type": "INTEGER"}], "rows": [[1]], "truncated": false,
        "compiled_sql": "select 1 as a", "elapsed_ms": 3,
        "warnings": [
            {"code": "reads_bronze", "message": "It holds every version of a row.", "line": 1, "column": 15, "name": "bronze.events", "replacement": null},
            {"code": "schema_missing", "message": "Write the schema.", "line": 1, "column": 15, "name": "calendar", "replacement": "silver.calendar"},
            {"code": "schema_ambiguous", "message": "gold.orders was read.", "line": 2, "column": 6, "name": "orders", "replacement": "gold.orders"},
        ],
    })
}

fn queried() -> Value {
    let mut queried = result();
    queried["model"] = json!({"schema": "gold", "depends_on": ["bronze.events", "gold.orders", "silver.calendar"], "problem": "It reads bronze.events."});
    queried
}

fn saved() -> Value {
    let mut saved = result();
    saved["schema"] = json!("gold");
    saved["name"] = json!("orders");
    saved["depends_on"] = json!(["silver.calendar", "silver.orders"]);
    saved
}

fn deleted() -> Value {
    json!({"schema": "gold", "name": "orders"})
}

/// What the orchestrator does.
#[derive(Clone, Copy, PartialEq)]
enum Dagster {
    Idle,
    RunActive,
    /// A run starts after the first check.
    RunStarts,
    CannotLoad,
}

/// Both services write what they are asked to one log, in order.
async fn services(dagster: Dagster, editor_delay: Duration) -> (String, String, Log) {
    let log = Log::default();
    let seen = Arc::clone(&log);
    let dagster_url = fake::serve(Duration::ZERO, move |_, body| {
        let query = body["query"].as_str().unwrap();
        let operation = query.split(['(', ' ']).nth(1).unwrap();
        seen.lock().unwrap().push(operation.to_owned());
        let data = match operation {
            "Active" => {
                assert_eq!(
                    body["variables"]["statuses"],
                    json!(["QUEUED", "STARTING", "STARTED", "CANCELING"])
                );
                let checked = seen.lock().unwrap().iter().filter(|o| *o == "Active").count();
                let started = dagster == Dagster::RunStarts && checked > 1;
                let runs = if dagster == Dagster::RunActive || started {
                    json!([{"runId": "x"}])
                } else {
                    json!([])
                };
                json!({"runsOrError": {"__typename": "Runs", "results": runs}})
            }
            "Refresh" => {
                assert_eq!(
                    body["variables"],
                    json!({"location": "demo", "key": "DbtProjectComponent[dbt]"})
                );
                if dagster == Dagster::CannotLoad {
                    json!({"refreshComponentState": {"__typename": "RefreshComponentStateError", "message": "dbt parse failed\n"}})
                } else {
                    json!({"refreshComponentState": {"__typename": "RefreshComponentStateSuccess"}})
                }
            }
            "Launch" => json!({"launchRun": {"__typename": "LaunchRunSuccess", "run": {"runId": "x"}}}),
            other => panic!("{other}"),
        };
        (200, json!({"data": data}))
    })
    .await;
    let seen = Arc::clone(&log);
    let editor_url = fake::serve(editor_delay, move |request, body| {
        seen.lock().unwrap().push(request.to_owned());
        let refused = |status, code, detail| (status, json!({"code": code, "detail": detail}));
        match (request, body["sql"].as_str()) {
            ("GET /models", None) => (200, models()),
            ("GET /tables", None) => (200, tables()),
            (_, Some("bad")) => refused(422, "invalid_sql", "Line 1: \u{1b}[2Jnot a SELECT."),
            (_, Some("crash")) => refused(502, "query_failed", "The query process failed."),
            (_, Some("html")) => (500, json!("not the service's error")),
            ("POST /query", Some(_)) => (200, queried()),
            ("PUT /models/silver/orders", _) => {
                refused(409, "model_name_taken", "A model of the project.")
            }
            ("DELETE /models/silver/orders", None) => {
                refused(404, "model_not_found", "No model of yours.")
            }
            ("PUT /models/gold/orders", Some(_)) => (200, saved()),
            ("DELETE /models/gold/orders", None) => (200, deleted()),
            _ => panic!("{request} {body}"),
        }
    })
    .await;
    (dagster_url, editor_url, log)
}

fn code(body: &Value) -> &str {
    body["code"].as_str().unwrap_or("")
}

#[tokio::test]
async fn queries_and_the_lists_are_passed_on() {
    let (_, editor, log) = services(Dagster::Idle, Duration::ZERO).await;
    // Neither needs the orchestrator.
    let config = config(None, Some(&editor));
    let (status, body, _) = call(&config, "GET", "/api/v1/models", None).await;
    assert_eq!((status, body), (200, models()));
    let (status, body, _) = call(&config, "GET", "/api/v1/tables", None).await;
    assert_eq!((status, body), (200, tables()));
    let (status, body, _) = call(&config, "POST", "/api/v1/query", Some((JSON, SQL))).await;
    assert_eq!((status, body), (200, queried()));
    assert_eq!(
        *log.lock().unwrap(),
        ["GET /models", "GET /tables", "POST /query"]
    );
}

/// The fake's answers have exactly the fields that the API's document requires.
#[test]
fn the_answers_have_the_documents_fields() {
    let doc: Value = serde_json::from_str(OPENAPI).unwrap();
    let schemas = &doc["components"]["schemas"];
    let has_fields = |value: &Value, required: &[&Value]| {
        let mut required: Vec<&str> = required
            .iter()
            .flat_map(|r| r.as_array().unwrap())
            .map(|f| f.as_str().unwrap())
            .collect();
        required.sort_unstable();
        let mut fields: Vec<&str> = value.as_object().unwrap().keys().map(|k| &**k).collect();
        fields.sort_unstable();
        assert_eq!(fields, required);
    };
    let query = &schemas["QueryResult"]["required"];
    has_fields(&tables()["tables"][0], &[&schemas["Table"]["required"]]);
    has_fields(&models()["models"][0], &[&schemas["Model"]["required"]]);
    let warning = &schemas["SqlWarning"];
    let mut codes = Vec::new();
    for given in result()["warnings"].as_array().unwrap() {
        has_fields(given, &[&warning["required"]]);
        codes.push(given["code"].clone());
    }
    assert_eq!(warning["properties"]["code"]["enum"], json!(codes));
    has_fields(&queried()["model"], &[&schemas["ModelPreview"]["required"]]);
    let preview = &doc["paths"]["/api/v1/query"]["post"]["responses"]["200"]["content"]["application/json"]
        ["schema"]["allOf"][1]["required"];
    has_fields(&queried(), &[query, preview]);
    let save = &doc["paths"]["/api/v1/models/{schema}/{name}"]["put"]["responses"]["200"]["content"]
        ["application/json"]["schema"]["allOf"][1]["required"];
    has_fields(&saved(), &[query, save]);
}

#[tokio::test]
async fn a_change_is_made_between_the_run_check_and_the_load() {
    let (dagster, editor, log) = services(Dagster::Idle, Duration::ZERO).await;
    let config = config(Some(&dagster), Some(&editor));
    let (status, body, _) = call(&config, "PUT", MODEL, Some((JSON, SQL))).await;
    assert_eq!((status, body), (200, saved()));
    let (status, body, _) = call(&config, "DELETE", MODEL, None).await;
    assert_eq!((status, body), (200, deleted()));
    assert_eq!(
        *log.lock().unwrap(),
        [
            "Active",
            "PUT /models/gold/orders",
            "Active",
            "Refresh",
            "Active",
            "DELETE /models/gold/orders",
            "Active",
            "Refresh"
        ]
    );
}

#[tokio::test]
async fn the_services_errors_pass_through_and_nothing_is_loaded() {
    let (dagster, editor, log) = services(Dagster::Idle, Duration::ZERO).await;
    let config = config(Some(&dagster), Some(&editor));
    for (method, path, sql, expected) in [
        ("POST", "/api/v1/query", "bad", (422, "invalid_sql")),
        ("POST", "/api/v1/query", "crash", (502, "query_failed")),
        ("POST", "/api/v1/query", "html", (502, "editor_error")),
        ("PUT", MODEL, "bad", (422, "invalid_sql")),
        ("PUT", SAME_NAME, "x", (409, "model_name_taken")),
        ("DELETE", SAME_NAME, "", (404, "model_not_found")),
    ] {
        let request = json!({"sql": sql}).to_string();
        let request = (method != "DELETE").then_some((JSON, request.as_str()));
        let (status, body, _) = call(&config, method, path, request).await;
        assert_eq!((status, code(&body)), expected, "{method} {path} {sql}");
        assert_eq!(body["status"], status);
        if sql == "bad" {
            assert_eq!(body["detail"], "Line 1: not a SELECT.");
        }
    }
    assert!(!log.lock().unwrap().contains(&"Refresh".to_owned()));
}

#[tokio::test]
async fn no_model_changes_while_a_run_is_active() {
    let (dagster, editor, log) = services(Dagster::RunActive, Duration::ZERO).await;
    let config = config(Some(&dagster), Some(&editor));
    for (method, body) in [("PUT", Some((JSON, SQL))), ("DELETE", None)] {
        let (status, body, _) = call(&config, method, MODEL, body).await;
        assert_eq!((status, code(&body)), (409, "run_active"), "{method}");
    }
    assert_eq!(*log.lock().unwrap(), ["Active", "Active"]);
}

#[tokio::test]
async fn a_change_that_is_not_loaded_says_so() {
    let (dagster, editor, _) = services(Dagster::CannotLoad, Duration::ZERO).await;
    let config = config(Some(&dagster), Some(&editor));
    let (status, body, _) = call(&config, "PUT", MODEL, Some((JSON, SQL))).await;
    assert_eq!((status, code(&body)), (502, "orchestrator_error"));
    let detail = body["detail"].as_str().unwrap();
    assert!(
        detail.starts_with("gold.orders was saved, but") && detail.contains("dbt parse failed"),
        "{detail}"
    );
    let (status, body, _) = call(&config, "DELETE", MODEL, None).await;
    assert_eq!((status, code(&body)), (502, "orchestrator_error"));
    let detail = body["detail"].as_str().unwrap();
    assert!(
        detail.starts_with("gold.orders was deleted, but"),
        "{detail}"
    );
}

#[tokio::test]
async fn a_run_that_started_during_the_save_is_not_ended() {
    let (dagster, editor, log) = services(Dagster::RunStarts, Duration::ZERO).await;
    let config = config(Some(&dagster), Some(&editor));
    let (status, problem, _) = call(&config, "PUT", MODEL, Some((JSON, SQL))).await;
    assert_eq!(status, 502, "{problem}");
    assert!(
        problem
            .to_string()
            .contains("was saved, but the pipeline has not loaded it"),
        "{problem}"
    );
    assert!(!log.lock().unwrap().contains(&"Refresh".to_owned()));
}

#[tokio::test]
async fn a_run_starts_after_the_change_in_progress() {
    // Long enough for the run request to arrive during the save.
    let (dagster, editor, log) = services(Dagster::Idle, Duration::from_millis(300)).await;
    let addr = start(&config(Some(&dagster), Some(&editor))).await;
    let save = tokio::spawn(call_at(addr, "PUT", MODEL, Some((JSON, SQL))));
    while log.lock().unwrap().len() < 2 {
        tokio::time::sleep(Duration::from_millis(5)).await;
    }
    let (status, _, _) = call_at(addr, "POST", "/api/v1/runs", None).await;
    assert_eq!((status, save.await.unwrap().0), (201, 200));
    assert_eq!(
        *log.lock().unwrap(),
        [
            "Active",
            "PUT /models/gold/orders",
            "Active",
            "Refresh",
            "Launch"
        ]
    );
}

#[tokio::test]
async fn a_save_is_completed_when_the_client_leaves() {
    let (dagster, editor, log) = services(Dagster::Idle, Duration::from_millis(50)).await;
    let addr = start(&config(Some(&dagster), Some(&editor))).await;
    let save = tokio::spawn(call_at(addr, "PUT", MODEL, Some((JSON, SQL))));
    while log.lock().unwrap().len() < 2 {
        tokio::time::sleep(Duration::from_millis(5)).await;
    }
    save.abort();
    let loaded = async {
        while !log.lock().unwrap().contains(&"Refresh".to_owned()) {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
    };
    tokio::time::timeout(Duration::from_secs(5), loaded)
        .await
        .expect("loaded");
}

#[tokio::test]
async fn bad_requests_are_refused_before_a_service_is_asked() {
    let (dagster, editor, log) = services(Dagster::Idle, Duration::ZERO).await;
    let config = config(Some(&dagster), Some(&editor));
    let long_sql = json!({"sql": "a".repeat(editor::MAX_SQL_BYTES + 1)}).to_string();
    let long_body = json!({"sql": "a".repeat(editor::MAX_BODY_BYTES)}).to_string();
    let huge_body = json!({"sql": "a".repeat(3 << 20)}).to_string();
    for (content_type, body, expected) in [
        ("text/plain", SQL, (415, "unsupported_media_type")),
        (JSON, "", (400, "invalid_body")),
        (JSON, "[]", (400, "invalid_body")),
        (JSON, "{}", (400, "invalid_body")),
        (JSON, r#"{"sql":1}"#, (400, "invalid_body")),
        (JSON, r#"{"sql":"x","limit":1}"#, (400, "invalid_body")),
        (JSON, &long_sql, (422, "invalid_sql")),
        (JSON, &long_body, (413, "payload_too_large")),
        (JSON, &huge_body, (413, "payload_too_large")),
    ] {
        for (method, path) in [("POST", "/api/v1/query"), ("PUT", MODEL)] {
            let (status, answer, _) = call(&config, method, path, Some((content_type, body))).await;
            let shown = &body[..body.len().min(40)];
            assert_eq!((status, code(&answer)), expected, "{method} {shown}");
        }
    }
    let long_name = format!("gold/{}", "a".repeat(editor::MAX_NAME_CHARS + 1));
    for name in [
        "gold/Store",
        "gold/1a",
        "silver/a-b",
        "gold/..%2Fhealth",
        "bronze/orders",
        "Gold/orders",
        "..%2Fgold/orders",
        &long_name,
    ] {
        let path = format!("/api/v1/models/{name}");
        let (status, body, _) = call(&config, "PUT", &path, Some((JSON, SQL))).await;
        assert_eq!((status, code(&body)), (400, "invalid_parameter"), "{name}");
        let (status, body, _) = call(&config, "DELETE", &path, None).await;
        assert_eq!((status, code(&body)), (404, "model_not_found"), "{name}");
    }
    assert!(log.lock().unwrap().is_empty());

    // The largest SQL, each byte written as an escape, is accepted.
    let escaped = format!(r#"{{"sql":"{}"}}"#, "\\u000a".repeat(editor::MAX_SQL_BYTES));
    let (status, body, _) = call(&config, "POST", "/api/v1/query", Some((JSON, &escaped))).await;
    assert_eq!(status, 200, "{body}");
}

#[tokio::test]
async fn a_missing_service_is_reported() {
    let (dagster, editor, log) = services(Dagster::Idle, Duration::ZERO).await;
    let gone = closed_url();
    for (dagster, editor, expected) in [
        (Some(&dagster), None, "editor_not_configured"),
        (Some(&dagster), Some(&gone), "editor_unavailable"),
        (None, Some(&editor), "orchestrator_not_configured"),
        (Some(&gone), Some(&editor), "orchestrator_unavailable"),
    ] {
        let config = config(dagster.map(|u| &**u), editor.map(|u| &**u));
        let (status, body, _) = call(&config, "PUT", MODEL, Some((JSON, SQL))).await;
        assert_eq!((status, code(&body)), (503, expected));
        if expected.starts_with("editor") {
            for (method, path, body) in [
                ("GET", "/api/v1/models", None),
                ("GET", "/api/v1/tables", None),
                ("POST", "/api/v1/query", Some((JSON, SQL))),
            ] {
                let (status, body, _) = call(&config, method, path, body).await;
                assert_eq!((status, code(&body)), (503, expected), "{path}");
            }
        }
    }
    let log = log.lock().unwrap();
    assert!(
        !log.iter().any(|l| l.starts_with("PUT")),
        "nothing was saved"
    );
}
