//! The Metrics pages (ADR-0025): the catalog, one metric to explore, and the
//! JSON routes that the page's script calls for the values of a chart and of a
//! filter. The Control Plane checks the requests; its reason for a refusal goes
//! to the page unchanged. Requests from other sites: see editor.rs.

use super::control_plane::{self, encode};
use super::editor::{EDITOR_TIMEOUT, answer};
use laravel::http::client;
use laravel::inertia::{self, Page, props};
use laravel::prelude::*;
use serde_json::Value;

const METRICS: &str = "/api/v1/metrics";

/// The catalog.
pub async fn show() -> Page {
    let (metrics, error, _) = control_plane::get_within(METRICS, EDITOR_TIMEOUT).await;
    inertia::render("Metrics", props! { metrics => metrics, error => error })
}

/// One metric. The definitions of the others are there to change to.
pub async fn explore(Params(metric): Params<String>) -> laravel::Result<Page> {
    let (metrics, error, _) = control_plane::get_within(METRICS, EDITOR_TIMEOUT).await;
    if let Some(Value::Array(listed)) = metrics.as_ref().map(|m| &m["metrics"])
        && !listed.iter().any(|m| m["name"] == metric)
    {
        laravel::abort!(404);
    }
    Ok(inertia::render(
        "MetricExplore",
        props! { metrics => metrics, error => error, metric => metric },
    ))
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
