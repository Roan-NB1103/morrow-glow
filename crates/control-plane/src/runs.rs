//! Pipeline runs through the orchestrator (roadmap re-plan 2026-12-24, A4;
//! founder decision 1): the Control Plane is the only client of a Dagster
//! webserver that accepts mutations, which runs on an internal network with
//! no published port. The published webserver stays read-only.
//!
//! The API follows the run APIs of managed orchestrators (Databricks Jobs
//! `run-now` with `idempotency_token`, Dagster+ `launchRun`):
//! - `GET /api/v1/runs` lists the newest runs;
//! - `POST /api/v1/runs` starts a run of every asset; with an
//!   `idempotency_key`, a repeated request answers the run that the first one
//!   started instead of starting another (the key is a tag of the run, so it
//!   holds across restarts of the Control Plane);
//! - `GET /api/v1/runs/{id}` reads one run; `POST /api/v1/runs/{id}/cancel`
//!   asks the orchestrator to stop it.
//!
//! Every start and cancel is written to standard error as one JSON audit line.

use morrow_glow_connector_sdk::Timestamp;
use morrow_glow_metadata_core::Uuid;
use serde_json::{Value, json};
use std::time::Duration;
use tokio::io::{AsyncReadExt, AsyncWriteExt};

/// The code location of the demo (demo/dagster) and its pipeline.
pub const LOCATION: &str = "demo";
pub const REPOSITORY: &str = "__repository__";
/// The pipeline the API starts: the dlt ingestion loads the new landing
/// batches into Bronze, dbt builds Silver and Gold and runs every test
/// (demo/dagster/src/mg_dagster/definitions.py). Its schedule runs it daily.
pub const JOB: &str = "retail_daily";
/// The jobs of the code location by name: the name people read, and what
/// it does.
pub const PIPELINES: [(&str, &str, &str); 2] = [
    (
        JOB,
        "Retail daily load",
        "Loads the new landing batches into Bronze (dlt), builds Silver and Gold (dbt) and runs every dbt test.",
    ),
    (
        "run_history_maintenance",
        "Run history maintenance",
        "Keeps the newest dbt run records and removes the others.",
    ),
];
/// Tags of a run: who started it here, the request's idempotency key, and
/// how it was started (`manual` through this API, `command_line` through
/// demo/dagster/scripts/dagster.sh, `schedule` by a schedule).
pub const TAG_LAUNCHED_BY: &str = "morrow-glow/launched_by";
pub const TAG_IDEMPOTENCY: &str = "morrow-glow/idempotency_key";
pub const TAG_TRIGGER: &str = "morrow-glow/trigger";
const TIMEOUT: Duration = Duration::from_secs(15);
const MAX_RESPONSE: usize = 4 << 20;
/// Where an HTTP/1.1 header ends, and where a chunk-size line ends (RFC 9112).
const HEADER_END: &[u8] = b"\r\n\r\n";
const CRLF: &[u8] = b"\r\n";
const MILLIS_PER_SECOND: i64 = 1000;

/// Page sizes, as the OpenAPI document states them: runs a list shows by
/// default and at most, events of one answer by default and at most, and
/// the most bytes of each output stream (project choices: one screen of
/// runs; one Dagster `logsForRun` page of events).
pub const DEFAULT_RUNS: u32 = 20;
pub const MAX_RUNS: u32 = 100;
pub const DEFAULT_EVENTS: u64 = morrow_glow_defaults::RUN_EVENTS_DEFAULT_COUNT;
pub const MAX_EVENTS: u64 = morrow_glow_defaults::RUN_EVENTS_MAX_COUNT;
pub const MAX_OUTPUT_BYTES: u32 = 256 << 10;
/// The longest idempotency key, cursor and captured-file key the API
/// accepts (OpenAPI `pattern` and `maxLength`); the web UI's server checks
/// the same values.
pub const MAX_KEY_CHARS: usize = morrow_glow_defaults::IDEMPOTENCY_KEY_MAX_CHARS;
pub const MAX_CURSOR_BYTES: usize = morrow_glow_defaults::RUN_CURSOR_MAX_CHARS;
pub const MAX_FILE_KEY_BYTES: usize = morrow_glow_defaults::RUN_FILE_KEY_MAX_CHARS;

/// Fields of a run in every answer.
const RUN_FIELDS: &str = "runId status jobName creationTime startTime endTime parentRunId rootRunId \
     tags { key value } \
     stats { ... on RunStatsSnapshot { stepsSucceeded stepsFailed materializations expectations } }";

/// Why a call to the orchestrator failed: `unavailable` (no connection, a
/// timeout, an HTTP error) or `error` (its answer was an error).
#[derive(Debug, PartialEq, Eq)]
pub enum Failure {
    Unavailable(String),
    Error(String),
    NotFound,
}

/// The orchestrator's GraphQL endpoint: `http://HOST:PORT`, no path.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Dagster {
    host: String,
    port: u16,
}

impl Dagster {
    pub fn parse(url: &str) -> Result<Self, String> {
        let rest = url
            .strip_prefix("http://")
            .ok_or_else(|| format!("{url:?}: the orchestrator URL is http://HOST:PORT"))?;
        let rest = rest.trim_end_matches('/');
        let (host, port) = rest
            .rsplit_once(':')
            .ok_or_else(|| format!("{url:?}: the orchestrator URL needs a port"))?;
        let port: u16 = port
            .parse()
            .map_err(|_| format!("{url:?}: the port is not a number"))?;
        let host_ok = !host.is_empty()
            && host
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'.' || b == b'-');
        if !host_ok || port == 0 {
            return Err(format!("{url:?}: the orchestrator URL is http://HOST:PORT"));
        }
        Ok(Self {
            host: host.to_owned(),
            port,
        })
    }

    /// POSTs a GraphQL document; the `data` of the answer.
    pub async fn graphql(&self, query: &str, variables: Value) -> Result<Value, Failure> {
        let body = json!({"query": query, "variables": variables}).to_string();
        let answer = tokio::time::timeout(TIMEOUT, self.post("/graphql", &body))
            .await
            .map_err(|_| {
                Failure::Unavailable("the orchestrator did not answer in time".to_owned())
            })??;
        let value: Value = serde_json::from_slice(&answer)
            .map_err(|e| Failure::Error(format!("the orchestrator sent invalid JSON: {e}")))?;
        if let Some(errors) = value
            .get("errors")
            .and_then(Value::as_array)
            .filter(|e| !e.is_empty())
        {
            let first = errors[0]
                .get("message")
                .and_then(Value::as_str)
                .unwrap_or("unknown error");
            return Err(Failure::Error(format!(
                "the orchestrator refused the request: {first}"
            )));
        }
        value
            .get("data")
            .cloned()
            .ok_or_else(|| Failure::Error("the orchestrator's answer has no data".to_owned()))
    }

    /// A minimal HTTP/1.1 client: one request per connection, the body of a
    /// 200 answer (Content-Length, chunked, or until the connection closes).
    async fn post(&self, path: &str, body: &str) -> Result<Vec<u8>, Failure> {
        let unavailable = |e: std::io::Error| {
            Failure::Unavailable(format!("the orchestrator is not reachable: {e}"))
        };
        let mut stream = tokio::net::TcpStream::connect((self.host.as_str(), self.port))
            .await
            .map_err(unavailable)?;
        let request = format!(
            "POST {path} HTTP/1.1\r\nHost: {}:{}\r\nContent-Type: application/json\r\nAccept: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
            self.host,
            self.port,
            body.len()
        );
        stream
            .write_all(request.as_bytes())
            .await
            .map_err(unavailable)?;
        let mut raw = Vec::new();
        let mut chunk = [0u8; 16 << 10]; // read buffer, 16 KiB
        loop {
            let n = stream.read(&mut chunk).await.map_err(unavailable)?;
            if n == 0 {
                break;
            }
            raw.extend_from_slice(&chunk[..n]);
            if raw.len() > MAX_RESPONSE {
                return Err(Failure::Error(
                    "the orchestrator's answer is too large".to_owned(),
                ));
            }
        }
        parse_response(&raw)
    }
}

/// The body of an HTTP/1.1 response that answered 200.
fn parse_response(raw: &[u8]) -> Result<Vec<u8>, Failure> {
    let split = raw
        .windows(HEADER_END.len())
        .position(|w| w == HEADER_END)
        .ok_or_else(|| {
            Failure::Unavailable("the orchestrator closed the connection early".to_owned())
        })?;
    let head = String::from_utf8_lossy(&raw[..split]).to_ascii_lowercase();
    let body = &raw[split + HEADER_END.len()..];
    let status = head.split(' ').nth(1).unwrap_or("");
    if status != "200" {
        return Err(Failure::Unavailable(format!(
            "the orchestrator answered HTTP {status}"
        )));
    }
    let header = |name: &str| {
        head.lines().find_map(|l| {
            l.strip_prefix(name)
                .and_then(|v| v.strip_prefix(':'))
                .map(str::trim)
        })
    };
    if header("transfer-encoding").is_some_and(|v| v.contains("chunked")) {
        return dechunk(body).ok_or_else(|| {
            Failure::Error("the orchestrator sent a broken chunked body".to_owned())
        });
    }
    match header("content-length").and_then(|v| v.parse::<usize>().ok()) {
        Some(n) if n <= body.len() => Ok(body[..n].to_vec()),
        Some(_) => Err(Failure::Unavailable(
            "the orchestrator's answer was cut off".to_owned(),
        )),
        None => Ok(body.to_vec()),
    }
}

fn dechunk(mut body: &[u8]) -> Option<Vec<u8>> {
    let mut out = Vec::new();
    loop {
        let line_end = body.windows(CRLF.len()).position(|w| w == CRLF)?;
        let size_text = std::str::from_utf8(&body[..line_end]).ok()?;
        // A chunk size is hexadecimal (RFC 9112 section 7.1).
        let size = usize::from_str_radix(size_text.split(';').next()?.trim(), 16).ok()?; // hex
        body = &body[line_end + CRLF.len()..];
        if size == 0 {
            return Some(out);
        }
        out.extend_from_slice(body.get(..size)?);
        body = body.get(size + CRLF.len()..)?;
    }
}

/// A key of `[A-Za-z0-9_-]`, 1 to `MAX_KEY_CHARS` characters.
pub fn valid_key(key: &str) -> bool {
    (1..=MAX_KEY_CHARS).contains(&key.len())
        && key
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
}

/// A Dagster run id (a UUID).
pub fn valid_run_id(id: &str) -> bool {
    Uuid::parse(id).is_ok()
}

pub async fn list(dagster: &Dagster, limit: u32) -> Result<Value, Failure> {
    let query = format!(
        "query Runs($limit: Int) {{ runsOrError(limit: $limit) {{ __typename \
         ... on Runs {{ results {{ {RUN_FIELDS} }} }} ... on PythonError {{ message }} }} }}"
    );
    let data = dagster.graphql(&query, json!({"limit": limit})).await?;
    let runs = result(&data["runsOrError"], "Runs")?;
    let runs: Vec<Value> = runs["results"]
        .as_array()
        .into_iter()
        .flatten()
        .map(run)
        .collect();
    Ok(json!({"runs": runs}))
}

/// The code location's jobs with their schedules: when each runs next.
pub async fn pipelines(dagster: &Dagster) -> Result<Value, Failure> {
    let query = format!(
        "query Schedules {{ schedulesOrError(repositorySelector: \
         {{repositoryLocationName: \"{LOCATION}\", repositoryName: \"{REPOSITORY}\"}}) {{ __typename \
         ... on Schedules {{ results {{ name cronSchedule executionTimezone pipelineName \
         scheduleState {{ status }} futureTicks(limit: 1) {{ results {{ timestamp }} }} }} }} \
         ... on PythonError {{ message }} ... on RepositoryNotFoundError {{ message }} }} }}"
    );
    let data = dagster.graphql(&query, json!({})).await?;
    let schedules = result(&data["schedulesOrError"], "Schedules")?;
    let schedules = schedules["results"].as_array().cloned().unwrap_or_default();
    let pipelines: Vec<Value> = PIPELINES
        .iter()
        .map(|(name, title, description)| {
            let schedule = schedules
                .iter()
                .find(|s| s["pipelineName"] == *name)
                .map_or(Value::Null, |s| {
                    let running = s["scheduleState"]["status"] == "RUNNING";
                    json!({
                        "name": s["name"],
                        "cron": s["cronSchedule"],
                        "timezone": s["executionTimezone"],
                        "running": running,
                        "next_run_at": if running {
                            s["futureTicks"]["results"][0]["timestamp"].as_f64().map(rfc3339)
                        } else {
                            None
                        },
                    })
                });
            json!({"name": name, "title": title, "description": description, "schedule": schedule})
        })
        .collect();
    Ok(json!({"pipelines": pipelines}))
}

pub async fn get(dagster: &Dagster, id: &str) -> Result<Value, Failure> {
    let query = format!(
        "query Run($id: ID!) {{ runOrError(runId: $id) {{ __typename \
         ... on Run {{ {RUN_FIELDS} }} ... on RunNotFoundError {{ message }} ... on PythonError {{ message }} }} }}"
    );
    let data = dagster.graphql(&query, json!({"id": id})).await?;
    Ok(run(result(&data["runOrError"], "Run")?))
}

/// Starts a run of the pipeline (JOB), or finds the run an earlier request
/// with the same key started. `Ok((run, true))` when this call started it.
pub async fn launch(
    dagster: &Dagster,
    key: Option<&str>,
    principal: &str,
) -> Result<(Value, bool), Failure> {
    if let Some(key) = key {
        let query = format!(
            "query Existing($tags: [ExecutionTag!]) {{ runsOrError(filter: {{tags: $tags}}, limit: 1) {{ __typename \
             ... on Runs {{ results {{ {RUN_FIELDS} }} }} ... on PythonError {{ message }} }} }}"
        );
        let tags = json!([{"key": TAG_IDEMPOTENCY, "value": key}]);
        let data = dagster.graphql(&query, json!({"tags": tags})).await?;
        if let Some(existing) = result(&data["runsOrError"], "Runs")?["results"]
            .as_array()
            .and_then(|r| r.first())
        {
            return Ok((run(existing), false));
        }
    }
    let mut tags = vec![
        json!({"key": "dagster/retry_strategy", "value": "FROM_ASSET_FAILURE"}),
        json!({"key": TAG_LAUNCHED_BY, "value": principal}),
        json!({"key": TAG_TRIGGER, "value": "manual"}),
    ];
    if let Some(key) = key {
        tags.push(json!({"key": TAG_IDEMPOTENCY, "value": key}));
    }
    let query = format!(
        "mutation Launch($params: ExecutionParams!) {{ launchRun(executionParams: $params) {{ __typename \
         ... on LaunchRunSuccess {{ run {{ {RUN_FIELDS} }} }} \
         ... on Error {{ message }} }} }}"
    );
    let params = json!({
        "selector": {"repositoryLocationName": LOCATION, "repositoryName": REPOSITORY, "jobName": JOB},
        "executionMetadata": {"tags": tags},
    });
    let data = dagster.graphql(&query, json!({"params": params})).await?;
    let started = result(&data["launchRun"], "LaunchRunSuccess")?;
    Ok((run(&started["run"]), true))
}

pub async fn cancel(dagster: &Dagster, id: &str) -> Result<Value, Failure> {
    let query = format!(
        "mutation Cancel($id: String!) {{ terminateRun(runId: $id) {{ __typename \
         ... on TerminateRunSuccess {{ run {{ {RUN_FIELDS} }} }} \
         ... on TerminateRunFailure {{ message run {{ {RUN_FIELDS} }} }} \
         ... on RunNotFoundError {{ message }} ... on PythonError {{ message }} }} }}"
    );
    let data = dagster.graphql(&query, json!({"id": id})).await?;
    let answer = &data["terminateRun"];
    if answer["__typename"] == "TerminateRunFailure" {
        // A run that has already ended cannot be stopped: answer it as it is.
        return Ok(run(&answer["run"]));
    }
    Ok(run(&result(answer, "TerminateRunSuccess")?["run"]))
}

/// A cursor the orchestrator gave out, passed back as is: base64 for events
/// (Dagster's EventLogCursor), two byte offsets `stdout:stderr` for output.
pub fn valid_cursor(cursor: &str) -> bool {
    (1..=MAX_CURSOR_BYTES).contains(&cursor.len())
        && cursor
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"+/=:".contains(&b))
}

/// The key of a run's captured output file, as a LogsCapturedEvent names it.
pub fn valid_file_key(key: &str) -> bool {
    (1..=MAX_FILE_KEY_BYTES).contains(&key.len())
        && key
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_-.".contains(&b))
}

/// The run's events after `after` (from the start without it), oldest first,
/// with the run's status so that a reader knows when to stop following.
pub async fn events(
    dagster: &Dagster,
    id: &str,
    after: Option<&str>,
    limit: u64,
) -> Result<Value, Failure> {
    let query = "query Events($id: ID!, $after: String, $limit: Int) { \
         runOrError(runId: $id) { __typename ... on Run { status } ... on RunNotFoundError { message } ... on PythonError { message } } \
         logsForRun(runId: $id, afterCursor: $after, limit: $limit) { __typename \
         ... on EventConnection { cursor hasMore events { __typename \
         ... on MessageEvent { message timestamp level stepKey eventType } \
         ... on ErrorEvent { error { message cause { message } } } \
         ... on LogsCapturedEvent { fileKey stepKeys } } } \
         ... on RunNotFoundError { message } ... on PythonError { message } } }";
    let data = dagster
        .graphql(query, json!({"id": id, "after": after, "limit": limit}))
        .await?;
    let run = result(&data["runOrError"], "Run")?;
    let connection = result(&data["logsForRun"], "EventConnection")?;
    let events: Vec<Value> = connection["events"]
        .as_array()
        .into_iter()
        .flatten()
        .map(event)
        .collect();
    Ok(json!({
        "status": run["status"].as_str().map(str::to_ascii_lowercase),
        "events": events,
        "cursor": connection["cursor"],
        "has_more": connection["hasMore"],
    }))
}

/// One event as the API shows it: text only, cleaned of control sequences.
pub fn event(e: &Value) -> Value {
    let text = |v: &Value| v.as_str().map(clean_text);
    let error = e["error"]["message"].as_str().map(|message| {
        let mut message = clean_text(message);
        if let Some(cause) = e["error"]["cause"]["message"].as_str() {
            message.push_str("\nCaused by: ");
            message.push_str(&clean_text(cause));
        }
        message
    });
    let time = e["timestamp"]
        .as_str()
        .and_then(|t| t.parse::<f64>().ok())
        .map(|ms| rfc3339(ms / 1000.0));
    json!({
        "time": time,
        "level": e["level"].as_str().map(str::to_ascii_lowercase),
        "kind": e["eventType"].as_str().map(str::to_ascii_lowercase),
        "step": text(&e["stepKey"]),
        "message": text(&e["message"]).unwrap_or_default(),
        "error": error,
        "file": e["fileKey"].as_str().filter(|k| valid_file_key(k)),
    })
}

/// The output that a run's steps wrote to stdout and stderr in the file
/// `file`, after `cursor` (from the start without it).
pub async fn output(
    dagster: &Dagster,
    id: &str,
    file: &str,
    cursor: Option<&str>,
) -> Result<Value, Failure> {
    let query = "query Output($key: [String!]!, $cursor: String, $limit: Int) { \
         capturedLogs(logKey: $key, cursor: $cursor, limit: $limit) { stdout stderr cursor } }";
    let data = dagster
        .graphql(
            query,
            json!({"key": [id, "compute_logs", file], "cursor": cursor, "limit": MAX_OUTPUT_BYTES}),
        )
        .await?;
    let logs = &data["capturedLogs"];
    let text = |v: &Value| v.as_str().map(clean_text).unwrap_or_default();
    Ok(json!({
        "file": file,
        "stdout": text(&logs["stdout"]),
        "stderr": text(&logs["stderr"]),
        "cursor": logs["cursor"],
    }))
}

/// Text that a page may show as is: line feeds and tabs stay, colour
/// sequences (ESC [ digits and semicolons m) stay for the log view to draw,
/// every other control character and escape sequence (cursor moves, screen
/// clears, window titles) goes. A carriage return ends a line.
pub fn clean_text(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    let mut chars = text.chars().peekable();
    while let Some(c) = chars.next() {
        match c {
            '\n' | '\t' => out.push(c),
            '\r' => {
                if chars.peek() != Some(&'\n') {
                    out.push('\n');
                }
            }
            '\u{1b}' => match chars.peek() {
                Some('[') => {
                    chars.next();
                    let mut body = String::new();
                    let mut last = None;
                    for c in chars.by_ref() {
                        if ('\u{40}'..='\u{7e}').contains(&c) {
                            last = Some(c);
                            break;
                        }
                        body.push(c);
                    }
                    if last == Some('m') && body.chars().all(|c| c.is_ascii_digit() || c == ';') {
                        out.push_str("\u{1b}[");
                        out.push_str(&body);
                        out.push('m');
                    }
                }
                Some(']') => {
                    // Operating system command: up to BEL or ESC \.
                    chars.next();
                    while let Some(c) = chars.next() {
                        if c == '\u{7}' {
                            break;
                        }
                        if c == '\u{1b}' && chars.peek() == Some(&'\\') {
                            chars.next();
                            break;
                        }
                    }
                }
                Some(_) => {
                    // Other escape sequences: intermediate bytes, then one final byte.
                    while chars
                        .peek()
                        .is_some_and(|c| ('\u{20}'..='\u{2f}').contains(c))
                    {
                        chars.next();
                    }
                    chars.next();
                }
                None => {}
            },
            c if c.is_control() => {}
            c => out.push(c),
        }
    }
    out
}

/// The value of a GraphQL union when it has the expected type.
fn result<'a>(value: &'a Value, expected: &str) -> Result<&'a Value, Failure> {
    match value["__typename"].as_str() {
        Some(t) if t == expected => Ok(value),
        Some("RunNotFoundError") => Err(Failure::NotFound),
        Some(other) => Err(Failure::Error(format!(
            "the orchestrator answered {other}: {}",
            value["message"].as_str().unwrap_or("no message")
        ))),
        None => Err(Failure::Error(
            "the orchestrator's answer has no type".to_owned(),
        )),
    }
}

/// A run as the API shows it.
pub fn run(r: &Value) -> Value {
    let tag = |name: &str| {
        r["tags"]
            .as_array()
            .into_iter()
            .flatten()
            .find(|t| t["key"] == name)
            .and_then(|t| t["value"].as_str())
            .map(str::to_owned)
    };
    let time = |field: &str| r[field].as_f64().map(rfc3339);
    let duration = match (r["startTime"].as_f64(), r["endTime"].as_f64()) {
        (Some(s), Some(e)) if e >= s => json!(((e - s) * 10.0).round() / 10.0),
        _ => Value::Null,
    };
    let stats = &r["stats"];
    let job = r["jobName"].as_str();
    let title = job.map(|job| {
        PIPELINES
            .iter()
            .find(|(name, _, _)| *name == job)
            .map_or(job, |(_, title, _)| title)
    });
    // A run the orchestrator started again after a failure has a parent run;
    // one a schedule started has the schedule's name.
    let trigger = if r["parentRunId"].is_string() {
        "retry"
    } else {
        match tag(TAG_TRIGGER).as_deref() {
            Some("manual") => "manual",
            Some("command_line") => "command_line",
            Some("schedule") => "schedule",
            _ if tag("dagster/schedule_name").is_some() => "schedule",
            _ => "other",
        }
    };
    json!({
        "id": r["runId"],
        "pipeline": {"name": job, "title": title},
        "trigger": trigger,
        "status": r["status"].as_str().map(str::to_ascii_lowercase),
        "created_at": time("creationTime"),
        "started_at": time("startTime"),
        "ended_at": time("endTime"),
        "duration_seconds": duration,
        "launched_by": tag(TAG_LAUNCHED_BY),
        "idempotency_key": tag(TAG_IDEMPOTENCY),
        "retry_of": r["parentRunId"],
        "steps_succeeded": stats["stepsSucceeded"],
        "steps_failed": stats["stepsFailed"],
        "materializations": stats["materializations"],
    })
}

/// Seconds since the Unix epoch as RFC 3339 in UTC, to the millisecond.
pub fn rfc3339(seconds: f64) -> String {
    // Dagster's timestamps are floats; the millisecond is the API's precision.
    let millis = (seconds * MILLIS_PER_SECOND as f64).round() as i64;
    let whole = Timestamp::from_unix_seconds_saturating(millis.div_euclid(MILLIS_PER_SECOND));
    let fraction = millis.rem_euclid(MILLIS_PER_SECOND);
    format!("{}.{fraction:03}Z", whole.to_string().trim_end_matches('Z'))
}

/// One JSON line on standard error for every change the API makes.
pub fn audit(event: &str, principal: &str, run_id: &Value, outcome: &str) {
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_or(0.0, |d| d.as_secs_f64());
    eprintln!(
        "{}",
        json!({"audit": event, "principal": principal, "run_id": run_id, "outcome": outcome, "time": rfc3339(now)})
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn times_are_rfc3339() {
        assert_eq!(rfc3339(0.0), "1970-01-01T00:00:00.000Z");
        assert_eq!(rfc3339(1_798_115_400.5), "2026-12-24T12:30:00.500Z");
        assert_eq!(rfc3339(951_782_400.0), "2000-02-29T00:00:00.000Z");
    }

    #[test]
    fn runs_name_their_pipeline_and_trigger() {
        let tagged = |key: &str, value: &str| json!({"jobName": JOB, "tags": [{"key": key, "value": value}]});
        assert_eq!(run(&tagged(TAG_TRIGGER, "schedule"))["trigger"], "schedule");
        assert_eq!(
            run(&tagged("dagster/schedule_name", "s"))["trigger"],
            "schedule"
        );
        let r = run(&tagged(TAG_TRIGGER, "command_line"));
        assert_eq!(
            (r["pipeline"]["title"].as_str(), r["trigger"].as_str()),
            (Some("Retail daily load"), Some("command_line"))
        );
        assert_eq!(run(&tagged(TAG_TRIGGER, "manual"))["trigger"], "manual");
        assert_eq!(run(&tagged(TAG_TRIGGER, "anything"))["trigger"], "other");
        let retry = json!({"jobName": JOB, "parentRunId": "x", "tags": [{"key": TAG_TRIGGER, "value": "manual"}]});
        assert_eq!(run(&retry)["trigger"], "retry");
        let other = run(&json!({"jobName": "some_job"}));
        assert_eq!(
            (
                other["pipeline"]["title"].as_str(),
                other["trigger"].as_str()
            ),
            (Some("some_job"), Some("other"))
        );
    }

    #[test]
    fn responses_are_parsed() {
        let plain = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}";
        assert_eq!(parse_response(plain).unwrap(), b"{}");
        let chunked = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n{\"\r\n3;x=1\r\na\":\r\n2\r\n1}\r\n0\r\n\r\n";
        assert_eq!(parse_response(chunked).unwrap(), b"{\"a\":1}");
        assert!(matches!(
            parse_response(b"HTTP/1.1 502 Bad\r\n\r\n"),
            Err(Failure::Unavailable(_))
        ));
        assert!(matches!(
            parse_response(b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\n{}"),
            Err(Failure::Unavailable(_))
        ));
    }

    #[test]
    fn urls_keys_and_ids_are_checked() {
        assert!(Dagster::parse("http://dagster-ops:3001").is_ok());
        for bad in [
            "https://x:1",
            "http://x",
            "http://x:0",
            "http://a b:1",
            "http://x:1/graphql?q",
        ] {
            assert!(Dagster::parse(bad).is_err(), "{bad}");
        }
        assert!(
            valid_key("ui-2026-12-24_1")
                && !valid_key("")
                && !valid_key("a b")
                && !valid_key(&"a".repeat(65))
        );
        assert!(valid_run_id("0f8c3f1e-5b8a-4c1e-9a43-2a1b3c4d5e6f"));
        assert!(
            !valid_run_id("0f8c3f1e-5b8a-4c1e-9a43-2a1b3c4d5e6")
                && !valid_run_id("../../etc/passwd-aaaaaaaaaaaaaaaaaaaa")
        );
    }
}
