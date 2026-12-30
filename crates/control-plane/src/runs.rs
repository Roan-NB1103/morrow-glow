//! Pipeline runs through the orchestrator (roadmap re-plan 2026-12-24, A4;
//! founder decision 1): the Control Plane is the only client of a Dagster
//! webserver that accepts mutations, which runs on an internal network with
//! no published port. The published webserver stays read-only.
//!
//! The API follows the run APIs of managed orchestrators (Databricks Jobs
//! `run-now` with `idempotency_token`, Dagster+ `launchRun`):
//! - `GET /api/v1/runs` lists the newest runs;
//! - `POST /api/v1/runs` starts a run of every asset, of the one model that
//!   `model` names (`gold.orders`), or of the tables of the own pipeline that
//!   `pipeline` names (ADR-0026); with an `idempotency_key`, a
//!   repeated request answers the run that the first one started instead of
//!   starting another (the key is a tag of the run, so it holds across
//!   restarts of the Control Plane);
//! - `GET /api/v1/runs/{id}` reads one run; `POST /api/v1/runs/{id}/cancel`
//!   asks the orchestrator to stop it.
//!
//! Every start and cancel is written to standard error as one JSON audit line.

use morrow_glow_connector_sdk::Timestamp;
use morrow_glow_metadata_core::Uuid;
use serde_json::{Value, json};

use crate::editor::ModelId;
use crate::http1;
use std::time::Duration;

/// The code location of the demo (demo/dagster) and its pipeline.
pub const LOCATION: &str = "demo";
pub const REPOSITORY: &str = "__repository__";
/// The pipeline the API starts: the dlt ingestion loads the new landing
/// batches into Bronze, dbt builds Silver and Gold and runs every test
/// (demo/dagster/src/mg_dagster/definitions.py). Its schedule is stopped until v1.0.0.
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
/// demo/dagster/scripts/dagster.sh, `schedule` by a schedule), and the model
/// (`schema.name`) when the run builds one model alone, or the own pipeline
/// when it builds the tables of one.
pub const TAG_LAUNCHED_BY: &str = "morrow-glow/launched_by";
pub const TAG_IDEMPOTENCY: &str = "morrow-glow/idempotency_key";
pub const TAG_TRIGGER: &str = "morrow-glow/trigger";
pub const TAG_MODEL: &str = "morrow-glow/model";
pub const TAG_PIPELINE: &str = "morrow-glow/pipeline";
/// The state of the code location that holds dbt's models (the component in
/// demo/dagster/src/mg_dagster/definitions.py, as Dagster names it).
const DBT_STATE_KEY: &str = "DbtProjectComponent[dbt]";
/// Statuses of a run that a reload of the code location would end.
const ACTIVE: [&str; 4] = ["QUEUED", "STARTING", "STARTED", "CANCELING"];
const MAX_RESPONSE: usize = 4 << 20;
/// Between two requests to stop a run that is starting.
const CANCEL_RETRY: Duration = Duration::from_millis(500);
/// Longer than Dagster lets a run start: `start_timeout_seconds` (180) and one
/// `poll_interval_seconds` (30) of demo/dagster/instance/dagster.yaml.
const CANCEL_LIMIT: Duration = Duration::from_secs(220);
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
/// timeout, an HTTP error), `error` (its answer was an error), or it does not
/// know the run or the model.
#[derive(Debug, PartialEq, Eq)]
pub enum Failure {
    Unavailable(String),
    Error(String),
    NotFound,
    UnknownModel,
}

/// What a run builds.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Target {
    /// Everything that the pipeline JOB builds, with the tests.
    Everything,
    /// One model, without its tests.
    Model(ModelId),
    /// The tables of an own pipeline, with their tests.
    Own { name: String, tables: Vec<String> },
}

impl Target {
    /// The model and the own pipeline, for the audit log.
    pub fn names(&self) -> (Option<String>, Option<&str>) {
        match self {
            Self::Everything => (None, None),
            Self::Model(model) => (Some(model.to_string()), None),
            Self::Own { name, .. } => (None, Some(name)),
        }
    }
}

/// Whether the project has a pipeline of this name.
pub fn is_project_pipeline(name: &str) -> bool {
    PIPELINES.iter().any(|(project, _, _)| *project == name)
}

/// The orchestrator's GraphQL endpoint: `http://HOST:PORT`, no path.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Dagster(http1::Address);

impl Dagster {
    pub fn parse(url: &str) -> Result<Self, String> {
        http1::Address::parse(url, "orchestrator").map(Self)
    }

    /// POSTs a GraphQL document; the `data` of the answer.
    pub async fn graphql(&self, query: &str, variables: Value) -> Result<Value, Failure> {
        self.graphql_within(http1::TIMEOUT, query, variables).await
    }

    async fn graphql_within(
        &self,
        limit: Duration,
        query: &str,
        variables: Value,
    ) -> Result<Value, Failure> {
        let body = json!({"query": query, "variables": variables}).to_string();
        let answer = self.post("/graphql", body, limit).await?;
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

    /// The body of a 200 answer to a POST.
    async fn post(&self, path: &str, body: String, limit: Duration) -> Result<Vec<u8>, Failure> {
        let response = self
            .0
            .send_json(hyper::Method::POST, path, body, MAX_RESPONSE, limit)
            .await
            .map_err(|e| match e {
                http1::Error::TooLarge => Failure::Error(format!("the orchestrator: {e}")),
                e => Failure::Unavailable(format!("the orchestrator: {e}")),
            })?;
        if response.status != http1::OK {
            return Err(Failure::Unavailable(format!(
                "the orchestrator answered HTTP {}",
                response.status
            )));
        }
        Ok(response.body.to_vec())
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

/// The newest runs, or those of one own pipeline.
pub async fn list(dagster: &Dagster, limit: u32, pipeline: Option<&str>) -> Result<Value, Failure> {
    let query = format!(
        "query Runs($limit: Int, $filter: RunsFilter) {{ runsOrError(limit: $limit, filter: $filter) {{ __typename \
         ... on Runs {{ results {{ {RUN_FIELDS} }} }} ... on PythonError {{ message }} }} }}"
    );
    let filter = pipeline.map(|name| json!({"tags": [{"key": TAG_PIPELINE, "value": name}]}));
    let data = dagster
        .graphql(&query, json!({"limit": limit, "filter": filter}))
        .await?;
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
pub async fn pipelines(dagster: &Dagster) -> Result<Vec<Value>, Failure> {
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
    let pipelines = PIPELINES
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
            json!({
                "name": name, "title": title, "description": description, "schedule": schedule,
                "custom": false, "tables": null, "include_upstream": null, "load_new_data": null,
                "builds": null, "problem": null,
            })
        })
        .collect();
    Ok(pipelines)
}

pub async fn get(dagster: &Dagster, id: &str) -> Result<Value, Failure> {
    let query = format!(
        "query Run($id: ID!) {{ runOrError(runId: $id) {{ __typename \
         ... on Run {{ {RUN_FIELDS} }} ... on RunNotFoundError {{ message }} ... on PythonError {{ message }} }} }}"
    );
    let data = dagster.graphql(&query, json!({"id": id})).await?;
    Ok(run(result(&data["runOrError"], "Run")?))
}

/// Whether a run is queued or in progress.
pub async fn any_active(dagster: &Dagster) -> Result<bool, Failure> {
    let query = "query Active($statuses: [RunStatus!]) { \
         runsOrError(filter: {statuses: $statuses}, limit: 1) { __typename \
         ... on Runs { results { runId } } ... on PythonError { message } } }";
    let data = dagster.graphql(query, json!({"statuses": ACTIVE})).await?;
    let runs = result(&data["runsOrError"], "Runs")?;
    Ok(runs["results"].as_array().is_some_and(|r| !r.is_empty()))
}

/// An own pipeline of the model editor as the API shows it: like one of the
/// project, with its name as the title.
pub fn own_pipeline(entry: &Value) -> Value {
    json!({
        "name": entry["name"], "title": entry["name"], "description": "", "schedule": null, "custom": true,
        "tables": entry["tables"], "include_upstream": entry["include_upstream"],
        "load_new_data": entry["load_new_data"], "builds": entry["builds"], "problem": entry["problem"],
    })
}

/// Makes the code location read dbt's models again; it reloads itself before
/// this answers.
pub async fn load_models(dagster: &Dagster) -> Result<(), Failure> {
    let query = "mutation Refresh($location: String!, $key: String!) { \
         refreshComponentState(locationName: $location, defsStateKey: $key) { __typename \
         ... on RefreshComponentStateError { message } ... on Error { message } } }";
    let data = dagster
        .graphql_within(
            http1::LONG_TIMEOUT,
            query,
            json!({"location": LOCATION, "key": DBT_STATE_KEY}),
        )
        .await?;
    result(
        &data["refreshComponentState"],
        "RefreshComponentStateSuccess",
    )
    .map(|_| ())
}

/// [`launch`], and for a saved model that the orchestrator does not know, once
/// more after loading the models: the load after its save may have failed.
/// The caller holds the pipeline lock, so no model changes meanwhile.
pub async fn launch_loaded(
    dagster: &Dagster,
    key: Option<&str>,
    target: &Target,
    principal: &str,
) -> Result<(Value, bool), Failure> {
    match launch(dagster, key, target, principal).await {
        // A load would end a run that is active.
        Err(Failure::UnknownModel) if !any_active(dagster).await? => {
            load_models(dagster).await?;
            launch(dagster, key, target, principal).await
        }
        answer => answer,
    }
}

/// The run that a request with this idempotency key started.
pub async fn started_with(dagster: &Dagster, key: &str) -> Result<Option<Value>, Failure> {
    let query = format!(
        "query Existing($tags: [ExecutionTag!]) {{ runsOrError(filter: {{tags: $tags}}, limit: 1) {{ __typename \
         ... on Runs {{ results {{ {RUN_FIELDS} }} }} ... on PythonError {{ message }} }} }}"
    );
    let tags = json!([{"key": TAG_IDEMPOTENCY, "value": key}]);
    let data = dagster.graphql(&query, json!({"tags": tags})).await?;
    let runs = &result(&data["runsOrError"], "Runs")?["results"];
    Ok(runs.as_array().and_then(|r| r.first()).map(run))
}

/// Starts a run of the pipeline (JOB), or of the target's tables alone, or finds the run
/// an earlier request with the same key started. `Ok((run, true))` when this call started it.
async fn launch(
    dagster: &Dagster,
    key: Option<&str>,
    target: &Target,
    principal: &str,
) -> Result<(Value, bool), Failure> {
    if let Some(key) = key
        && let Some(existing) = started_with(dagster, key).await?
    {
        return Ok((existing, false));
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
    let mut selector =
        json!({"repositoryLocationName": LOCATION, "repositoryName": REPOSITORY, "jobName": JOB});
    match target {
        Target::Everything => {}
        Target::Model(model) => {
            tags.push(json!({"key": TAG_MODEL, "value": model.to_string()}));
            selector["assetSelection"] = json!([{"path": model.asset_path()}]);
            selector["assetCheckSelection"] = json!([]);
        }
        Target::Own { name, tables } => {
            tags.push(json!({"key": TAG_PIPELINE, "value": name}));
            let assets = tables.iter().map(|table| {
                let path: Vec<&str> = table.split('.').collect();
                json!({"path": path})
            });
            // Without a selection of checks, a run has those of its tables.
            selector["assetSelection"] = assets.collect();
        }
    }
    let params = json!({
        "selector": selector,
        "executionMetadata": {"tags": tags},
    });
    let data = dagster.graphql(&query, json!({"params": params})).await?;
    if *target != Target::Everything && data["launchRun"]["__typename"] == "InvalidSubsetError" {
        return Err(Failure::UnknownModel);
    }
    let started = result(&data["launchRun"], "LaunchRunSuccess")?;
    Ok((run(&started["run"]), true))
}

/// Whether a run with this status goes on although it was asked to stop.
pub fn goes_on(status: Option<&str>) -> bool {
    matches!(status, Some("queued" | "starting" | "started"))
}

/// Asks the orchestrator to stop a run, and answers the run as it is then. It
/// refuses a run that is `STARTING` (about 7 s, measured on 2026-12-30): see
/// [`cancel_when_started`]. Dagster can also mark such a run as canceled, but
/// its process may be past the one place that reads the mark, and then does
/// all its work (seen on 2026-12-30).
pub async fn cancel(dagster: &Dagster, id: &str) -> Result<Value, Failure> {
    let query = format!(
        "mutation Cancel($id: String!) {{ \
         terminateRun(runId: $id, terminatePolicy: SAFE_TERMINATE) {{ __typename \
         ... on TerminateRunSuccess {{ run {{ {RUN_FIELDS} }} }} \
         ... on TerminateRunFailure {{ message run {{ {RUN_FIELDS} }} }} \
         ... on RunNotFoundError {{ message }} ... on PythonError {{ message }} }} }}"
    );
    let data = dagster.graphql(&query, json!({"id": id})).await?;
    let answer = &data["terminateRun"];
    if answer["__typename"] == "TerminateRunFailure" {
        // Refused: the run has ended or is starting. Answer it as it is.
        return Ok(run(&answer["run"]));
    }
    Ok(run(&result(answer, "TerminateRunSuccess")?["run"]))
}

/// Asks again until the run stops or has ended; false when it never did.
pub async fn cancel_when_started(dagster: &Dagster, id: &str) -> bool {
    let asking = async {
        loop {
            tokio::time::sleep(CANCEL_RETRY).await;
            // An orchestrator that does not answer now may answer the next time.
            if let Ok(run) = cancel(dagster, id).await
                && !goes_on(run["status"].as_str())
            {
                return;
            }
        }
    };
    tokio::time::timeout(CANCEL_LIMIT, asking).await.is_ok()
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
    let own = tag(TAG_PIPELINE);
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
        "pipeline": {"name": own.as_deref().or(job), "title": own.as_deref().or(title)},
        "model": tag(TAG_MODEL),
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

/// One JSON line on standard error for every change the API makes; `subject`
/// is an object of the ids that were changed.
pub fn audit(event: &str, principal: &str, subject: &Value, outcome: &str) {
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_or(0.0, |d| d.as_secs_f64());
    let mut line =
        json!({"audit": event, "principal": principal, "outcome": outcome, "time": rfc3339(now)});
    for (name, value) in subject.as_object().into_iter().flatten() {
        line[name] = value.clone();
    }
    eprintln!("{line}");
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
