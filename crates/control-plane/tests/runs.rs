//! The runs API against a fake orchestrator: a GraphQL endpoint on loopback
//! that records each request and answers like Dagster's webserver does.

mod common;

use common::fake::{self, call};
use morrow_glow_control_plane::{Config, runs};
use serde_json::{Value, json};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

const RUN_ID: &str = "0f8c3f1e-5b8a-4c1e-9a43-2a1b3c4d5e6f";

const STARTING_ID: &str = "0f8c3f1e-5b8a-4c1e-9a43-000000000001";

fn dagster_run(status: &str, key: Option<&str>) -> Value {
    let mut tags = vec![json!({"key": runs::TAG_LAUNCHED_BY, "value": "local"})];
    if let Some(key) = key {
        tags.push(json!({"key": runs::TAG_IDEMPOTENCY, "value": key}));
    }
    json!({
        "runId": RUN_ID, "status": status, "jobName": "retail_daily",
        "creationTime": 1_798_115_400.0, "startTime": 1_798_115_401.0, "endTime": 1_798_115_461.25,
        "parentRunId": null, "rootRunId": null, "tags": tags,
        "stats": {"stepsSucceeded": 30, "stepsFailed": 0, "materializations": 22, "expectations": 0}
    })
}

/// The run as launched, with the tags of the request.
fn launched(body: &Value) -> Value {
    let mut run = dagster_run("QUEUED", None);
    run["tags"] = body["variables"]["params"]["executionMetadata"]["tags"].clone();
    run
}

/// Answers by the operation in the query; `existing` is the run that a
/// tag filter finds.
fn answer(body: &Value, existing: bool) -> Value {
    let query = body["query"].as_str().unwrap_or("");
    if query.starts_with("query Existing") {
        let results = if existing {
            vec![dagster_run("SUCCESS", Some("k1"))]
        } else {
            vec![]
        };
        json!({"data": {"runsOrError": {"__typename": "Runs", "results": results}}})
    } else if query.starts_with("mutation Launch")
        && body["variables"]["params"]["selector"]["assetSelection"][0]["path"][1] == "unknown"
    {
        json!({"data": {"launchRun": {"__typename": "InvalidSubsetError", "message": "no AssetsDefinition"}}})
    } else if query.starts_with("mutation Launch") {
        json!({"data": {"launchRun": {"__typename": "LaunchRunSuccess", "run": launched(body)}}})
    } else if query.starts_with("query Runs") {
        json!({"data": {"runsOrError": {"__typename": "Runs", "results": [dagster_run("SUCCESS", None)]}}})
    } else if query.starts_with("query Run(") {
        if body["variables"]["id"] == RUN_ID {
            json!({"data": {"runOrError": dagster_run("STARTED", None).as_object().map(|o| {
                let mut o = o.clone(); o.insert("__typename".into(), json!("Run")); Value::Object(o)
            })}})
        } else {
            json!({"data": {"runOrError": {"__typename": "RunNotFoundError", "message": "not found"}}})
        }
    } else if query.starts_with("query Schedules") {
        json!({"data": {"schedulesOrError": {"__typename": "Schedules", "results": [
            {"name": "retail_daily_schedule", "cronSchedule": "0 6 * * *", "executionTimezone": "UTC",
             "pipelineName": "retail_daily", "scheduleState": {"status": "RUNNING"},
             "futureTicks": {"results": [{"timestamp": 1_798_178_400.0}]}},
            {"name": "run_history_maintenance_daily", "cronSchedule": "30 5 * * *", "executionTimezone": "UTC",
             "pipelineName": "run_history_maintenance", "scheduleState": {"status": "STOPPED"},
             "futureTicks": {"results": [{"timestamp": 1_798_176_600.0}]}}
        ]}}})
    } else if query.starts_with("query Events") {
        json!({"data": {
            "runOrError": {"__typename": "Run", "status": "STARTED"},
            "logsForRun": {"__typename": "EventConnection", "cursor": "eyJ0eXBlIjoib2Zmc2V0IiwidmFsdWUiOjJ9", "hasMore": false, "events": [
                {"__typename": "ExecutionStepStartEvent", "message": "Started execution of step \"bronze_ingestion\".",
                 "timestamp": "1798115401250", "level": "DEBUG", "stepKey": "bronze_ingestion", "eventType": "STEP_START"},
                {"__typename": "LogsCapturedEvent", "message": "Started capturing logs.", "timestamp": "1798115401300",
                 "level": "DEBUG", "stepKey": null, "eventType": "LOGS_CAPTURED", "fileKey": "bronze_ingestion", "stepKeys": ["bronze_ingestion"]},
                {"__typename": "ExecutionStepFailureEvent", "message": "\u{1b}]0;title\u{7}\u{1b}[2J\u{1b}[31mdbt failed\u{1b}[0m\r\n",
                 "timestamp": "1798115461000", "level": "ERROR", "stepKey": "dbt", "eventType": "STEP_FAILURE",
                 "error": {"message": "Failure: dbt build exited 1", "cause": {"message": "Database Error in model fct_orders"}}}
            ]}
        }})
    } else if query.starts_with("query Output") {
        json!({"data": {"capturedLogs": {"stdout": "loaded 2026-04-05\r\n\u{1b}[32mok\u{1b}[0m\n", "stderr": "", "cursor": "38:0"}}})
    } else if query.starts_with("query Active") {
        json!({"data": {"runsOrError": {"__typename": "Runs", "results": []}}})
    } else if query.starts_with("mutation Refresh") {
        json!({"data": {"refreshComponentState": {"__typename": "RefreshComponentStateSuccess"}}})
    } else if query.starts_with("mutation Cancel") && body["variables"]["id"] == STARTING_ID {
        // As Dagster 1.13.33: a run that is starting is not interrupted. Here it
        // has started when it is asked the third time.
        static ASKED: AtomicUsize = AtomicUsize::new(0);
        let (kind, status) = if ASKED.fetch_add(1, Ordering::Relaxed) < 2 {
            ("TerminateRunFailure", "STARTING")
        } else {
            ("TerminateRunSuccess", "CANCELING")
        };
        json!({"data": {"terminateRun": {"__typename": kind, "message": "", "run": dagster_run(status, None)}}})
    } else if query.starts_with("mutation Cancel") {
        json!({"data": {"terminateRun": {"__typename": "TerminateRunSuccess", "run": dagster_run("CANCELING", None)}}})
    } else {
        json!({"errors": [{"message": "unknown operation"}]})
    }
}

/// A fake orchestrator; the bodies it received.
async fn fake_dagster(existing: bool) -> (String, Arc<Mutex<Vec<Value>>>) {
    let seen = Arc::new(Mutex::new(Vec::new()));
    let log = Arc::clone(&seen);
    let url = fake::serve(Duration::ZERO, move |request, body| {
        assert_eq!(request, "POST /graphql");
        log.lock().unwrap().push(body.clone());
        (200, answer(body, existing))
    })
    .await;
    (url, seen)
}

fn config(dagster: Option<&str>) -> Config {
    fake::config(dagster, None)
}

#[tokio::test]
async fn a_run_is_launched_with_its_tags_and_found_again_by_its_key() {
    let (url, seen) = fake_dagster(false).await;
    let config = config(Some(&url));
    let (status, run, location) = call(&config, "POST", "/api/v1/runs", None).await;
    assert_eq!(status, 201, "{run}");
    assert_eq!(
        location.as_deref(),
        Some(format!("/api/v1/runs/{RUN_ID}").as_str())
    );
    assert_eq!(run["status"], "queued");
    assert_eq!(
        run["pipeline"],
        json!({"name": "retail_daily", "title": "Retail daily load"})
    );
    assert_eq!(run["started_at"], "2026-12-24T12:30:01.000Z");
    assert_eq!(run["duration_seconds"], 60.3);
    assert_eq!(run["materializations"], 22);
    let sent = seen.lock().unwrap().clone();
    assert_eq!(sent.len(), 1, "no key: no lookup");
    let params = &sent[0]["variables"]["params"];
    assert_eq!(params["selector"]["jobName"], runs::JOB);
    assert_eq!(params["selector"].get("assetSelection"), None);
    assert_eq!(run["model"], Value::Null);
    let tags = params["executionMetadata"]["tags"].to_string();
    assert!(
        tags.contains("FROM_ASSET_FAILURE") && tags.contains(r#""value":"local""#),
        "{tags}"
    );

    let (status, _, _) = call(
        &config,
        "POST",
        "/api/v1/runs",
        Some(("application/json", r#"{"idempotency_key":"k1"}"#)),
    )
    .await;
    assert_eq!(status, 201, "a new key starts a run");
    let sent = seen.lock().unwrap().clone();
    assert!(
        sent[1]["query"]
            .as_str()
            .unwrap()
            .starts_with("query Existing")
    );
    assert_eq!(sent[1]["variables"]["tags"][0]["value"], "k1");
    assert!(
        sent[2]["variables"]["params"]["executionMetadata"]["tags"]
            .to_string()
            .contains("k1")
    );

    let (url, seen) = fake_dagster(true).await;
    let config = self::config(Some(&url));
    let (status, run, _) = call(
        &config,
        "POST",
        "/api/v1/runs",
        Some((
            "application/json; charset=utf-8",
            r#"{"idempotency_key":"k1"}"#,
        )),
    )
    .await;
    assert_eq!(status, 200, "the same key answers the run it started");
    assert_eq!(run["idempotency_key"], "k1");
    assert_eq!(seen.lock().unwrap().len(), 1, "no second launch");
}

#[tokio::test]
async fn a_run_of_one_model_selects_it_alone_and_names_it() {
    let (url, seen) = fake_dagster(false).await;
    let config = config(Some(&url));
    // The same name in both schemas: the schema decides which one is built.
    for schema in ["silver", "gold"] {
        let model = format!("{schema}.orders");
        let body = json!({"model": model, "idempotency_key": "k1"}).to_string();
        let body = Some(("application/json", body.as_str()));
        let (status, run, _) = call(&config, "POST", "/api/v1/runs", body).await;
        assert_eq!(status, 201, "{run}");
        assert_eq!(run["model"], model);
        assert_eq!(run["idempotency_key"], "k1");
        let request = seen.lock().unwrap().last().unwrap().clone();
        let selector = &request["variables"]["params"]["selector"];
        assert_eq!(selector["jobName"], runs::JOB);
        assert_eq!(
            selector["assetSelection"],
            json!([{"path": [schema, "orders"]}])
        );
        assert_eq!(selector["assetCheckSelection"], json!([]));
    }

    let sent = seen.lock().unwrap().len();
    for model in ["orders", "bronze.orders", "gold.Orders", ""] {
        let body = json!({"model": model}).to_string();
        let body = Some(("application/json", body.as_str()));
        let (status, problem, _) = call(&config, "POST", "/api/v1/runs", body).await;
        assert_eq!(
            (status, problem["code"].as_str()),
            (400, Some("invalid_body")),
            "{model}"
        );
    }
    assert_eq!(seen.lock().unwrap().len(), sent, "nothing was started");

    let body = Some(("application/json", r#"{"model":"gold.unknown"}"#));
    let (status, problem, _) = call(&config, "POST", "/api/v1/runs", body).await;
    assert_eq!(
        (status, problem["code"].as_str()),
        (404, Some("model_not_found")),
        "{problem}"
    );
    let operations: Vec<String> = seen.lock().unwrap()[sent..]
        .iter()
        .map(|b| {
            b["query"]
                .as_str()
                .unwrap()
                .split(['(', ' '])
                .nth(1)
                .unwrap()
                .to_owned()
        })
        .collect();
    assert_eq!(
        operations,
        ["Launch", "Active", "Refresh", "Launch"],
        "the models are loaded once, in case their last load failed"
    );
}

#[tokio::test]
async fn pipelines_show_their_schedule_and_next_run() {
    let (url, _) = fake_dagster(false).await;
    let (status, body, _) = call(&config(Some(&url)), "GET", "/api/v1/pipelines", None).await;
    assert_eq!(status, 200, "{body}");
    let daily = &body["pipelines"][0];
    assert_eq!(
        (daily["name"].as_str(), daily["title"].as_str()),
        (Some("retail_daily"), Some("Retail daily load"))
    );
    assert_eq!(
        daily["schedule"],
        json!({"name": "retail_daily_schedule", "cron": "0 6 * * *", "timezone": "UTC",
               "running": true, "next_run_at": "2026-12-25T06:00:00.000Z"})
    );
    let maintenance = &body["pipelines"][1];
    assert_eq!(maintenance["schedule"]["running"], false);
    assert_eq!(
        maintenance["schedule"]["next_run_at"],
        Value::Null,
        "a stopped schedule has no next run"
    );
}

#[tokio::test]
async fn runs_are_listed_read_and_canceled() {
    let (url, seen) = fake_dagster(false).await;
    let config = config(Some(&url));
    let own = "/api/v1/runs?limit=5&pipeline=mine";
    let (status, _, _) = call(&config, "GET", own, None).await;
    assert_eq!(status, 200);
    assert_eq!(
        seen.lock().unwrap().last().unwrap()["variables"],
        json!({"limit": 5, "filter": {"tags": [{"key": runs::TAG_PIPELINE, "value": "mine"}]}})
    );
    let (status, list, _) = call(&config, "GET", "/api/v1/runs?limit=5", None).await;
    assert_eq!(status, 200);
    assert_eq!(list["runs"][0]["id"], RUN_ID);
    assert_eq!(list["runs"][0]["status"], "success");
    let (status, run, _) = call(&config, "GET", &format!("/api/v1/runs/{RUN_ID}"), None).await;
    assert_eq!((status, run["status"].as_str()), (200, Some("started")));
    let other = "11111111-2222-3333-4444-555555555555";
    let (status, body, _) = call(&config, "GET", &format!("/api/v1/runs/{other}"), None).await;
    assert_eq!(
        (status, body["code"].as_str()),
        (404, Some("run_not_found"))
    );
    let (status, run, _) = call(
        &config,
        "POST",
        &format!("/api/v1/runs/{RUN_ID}/cancel"),
        None,
    )
    .await;
    assert_eq!((status, run["status"].as_str()), (202, Some("canceling")));
}

#[tokio::test]
async fn a_run_that_is_starting_is_canceled_too() {
    let (url, seen) = fake_dagster(false).await;
    let path = format!("/api/v1/runs/{STARTING_ID}/cancel");
    let (status, run, _) = call(&config(Some(&url)), "POST", &path, None).await;
    assert_eq!((status, run["status"].as_str()), (202, Some("canceling")));
    // The request is over; the Control Plane asks until the run has started.
    tokio::time::sleep(Duration::from_secs(2)).await;
    assert_eq!(seen.lock().unwrap().len(), 3, "asked until it stops");
}

#[tokio::test]
async fn bad_requests_are_refused_before_the_orchestrator_is_asked() {
    let (url, seen) = fake_dagster(false).await;
    let config = config(Some(&url));
    for (path, code) in [
        ("/api/v1/runs?limit=0", 400),
        ("/api/v1/runs?limit=101", 400),
        ("/api/v1/runs?pipeline=retail_daily", 400),
        ("/api/v1/runs?pipeline=A", 400),
        ("/api/v1/runs?status=x", 400),
        ("/api/v1/runs/not-a-run-id", 404),
        ("/api/v1/runs/..%2F..%2Fetc", 404),
    ] {
        assert_eq!(call(&config, "GET", path, None).await.0, code, "{path}");
    }
    for (content_type, body, code) in [
        ("text/plain", r#"{"idempotency_key":"k"}"#, 415),
        ("application/json", "[]", 400),
        ("application/json", "{", 400),
        ("application/json", r#"{"job":"other"}"#, 400),
        ("application/json", r#"{"idempotency_key":"a b"}"#, 400),
        ("application/json", r#"{"idempotency_key":7}"#, 400),
        ("application/json", r#"{"model":7}"#, 400),
        ("application/json", r#"{"model":""}"#, 400),
        ("application/json", r#"{"model":"../a"}"#, 400),
    ] {
        let (status, problem, _) =
            call(&config, "POST", "/api/v1/runs", Some((content_type, body))).await;
        assert_eq!(status, code, "{content_type} {body}: {problem}");
    }
    let large = format!(r#"{{"idempotency_key":"{}"}}"#, "a".repeat(5000));
    assert_eq!(
        call(
            &config,
            "POST",
            "/api/v1/runs",
            Some(("application/json", &large))
        )
        .await
        .0,
        413
    );
    assert_eq!(
        call(
            &config,
            "GET",
            &format!("/api/v1/runs/{RUN_ID}/cancel"),
            None
        )
        .await
        .0,
        405
    );
    assert_eq!(call(&config, "DELETE", "/api/v1/runs", None).await.0, 405);
    assert!(
        seen.lock().unwrap().is_empty(),
        "nothing reached the orchestrator"
    );
}

#[tokio::test]
async fn a_missing_or_unreachable_orchestrator_is_reported() {
    let (status, body, _) = call(&config(None), "GET", "/api/v1/runs", None).await;
    assert_eq!(
        (status, body["code"].as_str()),
        (503, Some("orchestrator_not_configured"))
    );
    // A port with no listener.
    let closed = std::net::TcpListener::bind("127.0.0.1:0")
        .unwrap()
        .local_addr()
        .unwrap()
        .port();
    let config = config(Some(&format!("http://127.0.0.1:{closed}")));
    let (status, body, _) = call(&config, "POST", "/api/v1/runs", None).await;
    assert_eq!(
        (status, body["code"].as_str()),
        (503, Some("orchestrator_unavailable"))
    );
}

#[tokio::test]
async fn a_runs_events_are_read_after_a_cursor_and_cleaned_of_control_sequences() {
    let (url, seen) = fake_dagster(false).await;
    let config = config(Some(&url));
    // A cursor with "+" "/" "=" arrives percent-encoded.
    let path = format!("/api/v1/runs/{RUN_ID}/events?after=eyJ0%2Bc%2Fs%3D&limit=50");
    let (status, page, _) = call(&config, "GET", &path, None).await;
    assert_eq!(status, 200, "{page}");
    let sent = seen.lock().unwrap().clone();
    assert_eq!(
        sent[0]["variables"],
        json!({"id": RUN_ID, "after": "eyJ0+c/s=", "limit": 50})
    );
    assert_eq!(page["status"], "started");
    assert_eq!(page["cursor"], "eyJ0eXBlIjoib2Zmc2V0IiwidmFsdWUiOjJ9");
    assert_eq!(page["has_more"], false);
    let events = page["events"].as_array().unwrap();
    assert_eq!(events.len(), 3);
    assert_eq!(events[0]["time"], "2026-12-24T12:30:01.250Z");
    assert_eq!(events[0]["kind"], "step_start");
    assert_eq!(events[0]["step"], "bronze_ingestion");
    assert_eq!(events[1]["file"], "bronze_ingestion");
    // The window title and the screen clear go; the colour stays.
    assert_eq!(events[2]["message"], "\u{1b}[31mdbt failed\u{1b}[0m\n");
    assert_eq!(events[2]["level"], "error");
    assert_eq!(
        events[2]["error"],
        "Failure: dbt build exited 1\nCaused by: Database Error in model fct_orders"
    );

    // Without parameters: from the start, 200 at most.
    let (status, _, _) = call(
        &config,
        "GET",
        &format!("/api/v1/runs/{RUN_ID}/events"),
        None,
    )
    .await;
    assert_eq!(status, 200);
    let sent = seen.lock().unwrap().clone();
    assert_eq!(
        sent[1]["variables"],
        json!({"id": RUN_ID, "after": null, "limit": 200})
    );
}

#[tokio::test]
async fn a_runs_output_is_read_by_file_and_cursor() {
    let (url, seen) = fake_dagster(false).await;
    let config = config(Some(&url));
    let path = format!("/api/v1/runs/{RUN_ID}/output?file=bronze_ingestion&cursor=10%3A0");
    let (status, out, _) = call(&config, "GET", &path, None).await;
    assert_eq!(status, 200, "{out}");
    assert_eq!(out["stdout"], "loaded 2026-04-05\n\u{1b}[32mok\u{1b}[0m\n");
    assert_eq!(out["cursor"], "38:0");
    let sent = seen.lock().unwrap().clone();
    assert!(
        sent[0]["query"].as_str().unwrap().starts_with("query Run("),
        "the run is checked first"
    );
    assert_eq!(
        sent[1]["variables"],
        json!({"key": [RUN_ID, "compute_logs", "bronze_ingestion"], "cursor": "10:0", "limit": runs::MAX_OUTPUT_BYTES})
    );
    // A run the orchestrator does not know: 404, and no output is read.
    let other = "1f8c3f1e-5b8a-4c1e-9a43-2a1b3c4d5e6f";
    let (status, _, _) = call(
        &config,
        "GET",
        &format!("/api/v1/runs/{other}/output?file=dbt"),
        None,
    )
    .await;
    assert_eq!(status, 404);
    assert_eq!(seen.lock().unwrap().len(), 3);
}

#[tokio::test]
async fn bad_log_parameters_are_refused_before_the_orchestrator_is_asked() {
    let (url, seen) = fake_dagster(false).await;
    let config = config(Some(&url));
    for query in [
        "events?after=a%20b",
        "events?after=%7B%7D",
        "events?limit=0",
        "events?limit=501",
        "events?limit=x",
        "events?page=2",
        "events?after=%ZZ",
        "output",
        "output?file=..%2Fsecrets",
        "output?file=a%2Fb",
        "output?file=dbt&cursor=1%3B2",
        "output?file=dbt&tail=1",
    ] {
        let (status, body, _) = call(
            &config,
            "GET",
            &format!("/api/v1/runs/{RUN_ID}/{query}"),
            None,
        )
        .await;
        assert_eq!(status, 400, "{query}: {body}");
        assert_eq!(body["code"], "invalid_parameter", "{query}");
    }
    let (status, _, _) = call(&config, "GET", "/api/v1/runs/not-a-run/events", None).await;
    assert_eq!(status, 404);
    assert!(seen.lock().unwrap().is_empty());
}

#[test]
fn clean_text_keeps_colours_and_drops_every_other_control() {
    assert_eq!(runs::clean_text("a\rb\r\nc"), "a\nb\nc");
    assert_eq!(
        runs::clean_text("\u{1b}[1;32mok\u{1b}[0m"),
        "\u{1b}[1;32mok\u{1b}[0m"
    );
    assert_eq!(runs::clean_text("x\u{1b}[2Ky\u{1b}[10;5Hz"), "xyz");
    assert_eq!(
        runs::clean_text("\u{1b}]8;;http://e.x\u{1b}\\link\u{1b}]8;;\u{7}"),
        "link"
    );
    assert_eq!(
        runs::clean_text("bell\u{7} c1\u{9b}31m del\u{7f}"),
        "bell c131m del"
    );
    assert_eq!(runs::clean_text("\u{1b}[?25l\u{1b}(Bhidden"), "hidden");
    assert_eq!(runs::clean_text("tab\there\u{1b}"), "tab\there");
}
