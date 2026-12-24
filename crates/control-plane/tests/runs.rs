//! The runs API against a fake orchestrator: a GraphQL endpoint on loopback
//! that records each request and answers like Dagster's webserver does.

use morrow_glow_control_plane::{Config, DEFAULT_HOSTS, Sources, Token, router, runs};
use serde_json::{Value, json};
use std::sync::{Arc, Mutex};
use tokio::io::{AsyncReadExt, AsyncWriteExt};

const TOKEN: &str = "test-token-0123456789-abcdefghijklmnopqrstuvwxyz";
const RUN_ID: &str = "0f8c3f1e-5b8a-4c1e-9a43-2a1b3c4d5e6f";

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
    } else if query.starts_with("mutation Launch") {
        json!({"data": {"launchRun": {"__typename": "LaunchRunSuccess", "run": dagster_run("QUEUED", None)}}})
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
    } else if query.starts_with("mutation Cancel") {
        json!({"data": {"terminateRun": {"__typename": "TerminateRunSuccess", "run": dagster_run("CANCELING", None)}}})
    } else {
        json!({"errors": [{"message": "unknown operation"}]})
    }
}

/// A fake orchestrator; the bodies it received.
async fn fake_dagster(existing: bool) -> (String, Arc<Mutex<Vec<Value>>>) {
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://127.0.0.1:{}", listener.local_addr().unwrap().port());
    let seen = Arc::new(Mutex::new(Vec::new()));
    let log = Arc::clone(&seen);
    tokio::spawn(async move {
        loop {
            let (mut stream, _) = listener.accept().await.unwrap();
            let mut raw = Vec::new();
            let mut buf = [0u8; 8192];
            let body = loop {
                let n = stream.read(&mut buf).await.unwrap();
                raw.extend_from_slice(&buf[..n]);
                let text = String::from_utf8_lossy(&raw).to_string();
                if let Some((head, body)) = text.split_once("\r\n\r\n") {
                    let len: usize = head
                        .lines()
                        .find_map(|l| {
                            l.to_ascii_lowercase()
                                .strip_prefix("content-length:")
                                .map(|v| v.trim().parse().unwrap())
                        })
                        .unwrap_or(0);
                    if body.len() >= len {
                        assert!(head.starts_with("POST /graphql HTTP/1.1"), "{head}");
                        break serde_json::from_str::<Value>(body).unwrap();
                    }
                }
                if n == 0 {
                    return;
                }
            };
            log.lock().unwrap().push(body.clone());
            // Chunked, as uvicorn sends large answers.
            let out = answer(&body, existing).to_string();
            let (a, b) = out.split_at(out.len() / 2);
            let reply = format!(
                "HTTP/1.1 200 OK\r\ncontent-type: application/json\r\ntransfer-encoding: chunked\r\n\r\n{:x}\r\n{a}\r\n{:x}\r\n{b}\r\n0\r\n\r\n",
                a.len(),
                b.len()
            );
            stream.write_all(reply.as_bytes()).await.unwrap();
        }
    });
    (url, seen)
}

fn config(dagster: Option<&str>) -> Config {
    Config {
        listen: "127.0.0.1:0".parse().unwrap(),
        container: false,
        allowed_hosts: DEFAULT_HOSTS.iter().map(|h| (*h).to_owned()).collect(),
        sources: Sources {
            dbt: None,
            dlt_runs: None,
            metrics: None,
            ontology: None,
            open_ontologies: None,
            environment: "playground".to_owned(),
        },
        token: Some(Token::parse(TOKEN).unwrap()),
        dagster: dagster.map(|u| runs::Dagster::parse(u).unwrap()),
    }
}

async fn call(
    config: &Config,
    method: &str,
    path: &str,
    body: Option<(&str, &str)>,
) -> (u16, Value, Option<String>) {
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    let app = router(config);
    tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
    let mut stream = tokio::net::TcpStream::connect(addr).await.unwrap();
    let (content_type, text) = body.unwrap_or(("", ""));
    let content_type = if content_type.is_empty() {
        String::new()
    } else {
        format!("Content-Type: {content_type}\r\n")
    };
    let request = format!(
        "{method} {path} HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer {TOKEN}\r\n{content_type}Content-Length: {}\r\nConnection: close\r\n\r\n{text}",
        text.len()
    );
    stream.write_all(request.as_bytes()).await.unwrap();
    let mut raw = String::new();
    stream.read_to_string(&mut raw).await.unwrap();
    let (head, body) = raw.split_once("\r\n\r\n").unwrap();
    let status = head.split(' ').nth(1).unwrap().parse().unwrap();
    let location = head.lines().find_map(|l| {
        l.to_ascii_lowercase()
            .strip_prefix("location: ")
            .map(str::to_owned)
    });
    (
        status,
        serde_json::from_str(body).unwrap_or(Value::Null),
        location,
    )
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
    let (url, _) = fake_dagster(false).await;
    let config = config(Some(&url));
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
async fn bad_requests_are_refused_before_the_orchestrator_is_asked() {
    let (url, seen) = fake_dagster(false).await;
    let config = config(Some(&url));
    for (path, code) in [
        ("/api/v1/runs?limit=0", 400),
        ("/api/v1/runs?limit=101", 400),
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
