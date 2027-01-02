//! The Metrics pages (ADR-0025): the catalog, one metric or saved chart to
//! explore, the forms for what tables mean and for a person's own metrics, and
//! the JSON routes that the pages' scripts call. The Control Plane checks the requests; its reason for a refusal goes
//! to the page unchanged. Requests from other sites: see editor.rs.

use super::control_plane::{self, encode};
use super::editor::{EDITOR_TIMEOUT, answer};
use laravel::http::client;
use laravel::inertia::{self, Page, props};
use laravel::prelude::*;
use serde_json::Value;

const METRICS: &str = "/api/v1/metrics";

const DEFINITIONS: &str = "/api/v1/metrics/definitions";
const CHARTS: &str = "/api/v1/metrics/charts";
const TABLES: &str = "/api/v1/metrics/tables";

/// One of the lists above, or why there is none.
async fn listed(path: &str) -> (Option<Value>, Option<String>) {
    let (found, error, _) = control_plane::get_within(path, EDITOR_TIMEOUT).await;
    (found, error)
}

/// Whether the list `of` has an entry whose `field` is `value`; true when it could not be read.
fn has(found: Option<&Value>, of: &str, field: &str, value: &str) -> bool {
    match found.map(|f| &f[of]) {
        Some(Value::Array(entries)) => entries.iter().any(|e| e[field] == value),
        _ => true,
    }
}

/// The catalog and the saved charts.
pub async fn show() -> Page {
    let (metrics, error) = listed(METRICS).await;
    let (charts, charts_error) = listed(CHARTS).await;
    inertia::render(
        "Metrics",
        props! { metrics => metrics, error => error, charts => charts, charts_error => charts_error },
    )
}

/// One metric. The definitions of the others are there to change to.
pub async fn explore(Params(metric): Params<String>) -> laravel::Result<Page> {
    let (metrics, error) = listed(METRICS).await;
    if !has(metrics.as_ref(), "metrics", "name", &metric) {
        laravel::abort!(404);
    }
    let (charts, _) = listed(CHARTS).await;
    Ok(inertia::render(
        "MetricExplore",
        props! { metrics => metrics, error => error, metric => metric, charts => charts },
    ))
}

/// One saved chart.
pub async fn chart(Params(id): Params<String>) -> laravel::Result<Page> {
    let (charts, charts_error) = listed(CHARTS).await;
    if !has(charts.as_ref(), "charts", "id", &id) {
        laravel::abort!(404);
    }
    let (metrics, error) = listed(METRICS).await;
    Ok(inertia::render(
        "MetricChart",
        props! { metrics => metrics, error => charts_error.or(error), charts => charts, chart => id },
    ))
}

async fn form(metric: Option<String>) -> laravel::Result<Page> {
    let (metrics, error) = listed(METRICS).await;
    if let Some(name) = &metric
        && !has(metrics.as_ref(), "metrics", "name", name)
    {
        laravel::abort!(404);
    }
    let (tables, tables_error) = listed(TABLES).await;
    Ok(inertia::render(
        "MetricDefine",
        props! { metrics => metrics, tables => tables, error => error.or(tables_error), metric => metric },
    ))
}

/// The form for a new metric.
pub async fn create() -> laravel::Result<Page> {
    form(None).await
}

pub async fn edit(Params(metric): Params<String>) -> laravel::Result<Page> {
    form(Some(metric)).await
}

/// The tables and whether somebody said what they mean.
pub async fn tables() -> Page {
    let (tables, error) = listed(TABLES).await;
    inertia::render("TableMeanings", props! { tables => tables, error => error })
}

/// What one table means, with what its data suggests.
pub async fn table(Params((schema, name)): Params<(String, String)>) -> laravel::Result<Page> {
    let table = format!("{schema}.{name}");
    let (tables, error) = listed(TABLES).await;
    if !has(tables.as_ref(), "tables", "table", &table) {
        laravel::abort!(404);
    }
    let asked = tables
        .iter()
        .flat_map(|t| t["tables"].as_array().into_iter().flatten())
        .any(|t| t["table"] == *table && t["declared"] == false && t["built"] == true);
    let (proposal, proposal_error) = if asked {
        listed(&at(&[TABLES, &schema, &name])).await
    } else {
        (None, None)
    };
    // Shown beside the form: what uses the table.
    let (metrics, _) = listed(METRICS).await;
    let (charts, _) = listed(CHARTS).await;
    Ok(inertia::render(
        "TableMeaning",
        props! {
            tables => tables, error => error.or(proposal_error), table => table,
            proposal => proposal, metrics => metrics, charts => charts
        },
    ))
}

/// `parts` as a path; all but the first come from the address of a request.
fn at(parts: &[&str]) -> String {
    let mut path = parts[0].to_owned();
    for part in &parts[1..] {
        path.push('/');
        // A URL resolves `.` and `..`, also encoded, to another path; `-` is no name.
        path.push_str(&encode(if matches!(*part, "." | "..") {
            "-"
        } else {
            part
        }));
    }
    path
}

async fn put(path: &str, asked: Value) -> Response {
    answer(
        control_plane::send(path, |url| {
            client::put(url).json(asked).timeout(EDITOR_TIMEOUT)
        })
        .await,
    )
}

async fn remove(path: &str) -> Response {
    answer(control_plane::send(path, |url| client::delete(url).timeout(EDITOR_TIMEOUT)).await)
}

pub async fn save_table(
    Params((schema, name)): Params<(String, String)>,
    Json(asked): Json<Value>,
) -> Response {
    put(&at(&[TABLES, &schema, &name]), asked).await
}

pub async fn delete_table(Params((schema, name)): Params<(String, String)>) -> Response {
    remove(&at(&[TABLES, &schema, &name])).await
}

pub async fn save_metric(Params(metric): Params<String>, Json(mut asked): Json<Value>) -> Response {
    // The framework turns an empty text into null; the description may be empty.
    if let Some(description @ Value::Null) = asked.get_mut("description") {
        *description = "".into();
    }
    put(&at(&[DEFINITIONS, &metric]), asked).await
}

pub async fn delete_metric(Params(metric): Params<String>) -> Response {
    remove(&at(&[DEFINITIONS, &metric])).await
}

pub async fn create_chart(Json(asked): Json<Value>) -> Response {
    answer(
        control_plane::send(CHARTS, |url| {
            client::post(url).json(asked).timeout(EDITOR_TIMEOUT)
        })
        .await,
    )
}

pub async fn save_chart(Params(id): Params<String>, Json(asked): Json<Value>) -> Response {
    put(&at(&[CHARTS, &id]), asked).await
}

pub async fn delete_chart(Params(id): Params<String>) -> Response {
    remove(&at(&[CHARTS, &id])).await
}

pub async fn query(Json(asked): Json<Value>) -> Response {
    answer(
        control_plane::send("/api/v1/metrics/query", |url| {
            client::post(url).json(asked).timeout(EDITOR_TIMEOUT)
        })
        .await,
    )
}

#[laravel::query]
pub struct Values {
    pub dimension: String,
}

/// The values of a dimension to filter by.
pub async fn values(Query(input): Query<Values>) -> Response {
    let path = format!(
        "/api/v1/metrics/values?dimension={}",
        encode(&input.dimension)
    );
    answer(control_plane::send(&path, |url| client::get(url).timeout(EDITOR_TIMEOUT)).await)
}
