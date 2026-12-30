//! The Metrics pages against a faked Control Plane: the definitions reach the
//! pages, a question and its answer pass through unchanged, and so does the
//! reason of a refusal.

use laravel::http::client;
use laravel::testing::prelude::*;

const METRICS: &str = "127.0.0.1:8090/api/v1/metrics";

fn signed_in() -> serde_json::Value {
    json!({ "signed_in": true })
}

fn metrics() -> serde_json::Value {
    json!({ "metrics": [{ "name": "total_revenue", "label": "Total revenue" }] })
}

#[laravel::test]
async fn the_definitions_reach_the_pages(app: Application) {
    let http = client::fake().with(METRICS, metrics());
    app.get("/metrics")
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_inertia()
        .component("Metrics")
        .equals("metrics", metrics())
        .equals("error", serde_json::Value::Null);
    app.get("/metrics/explore/total_revenue?period=last30&by=gold.dim_store.store_id")
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_inertia()
        .component("MetricExplore")
        .equals("metrics", metrics())
        .equals("metric", "total_revenue");
    http.assert_sent_count(2);
}

#[laravel::test]
async fn an_unknown_metric_is_not_found(app: Application) {
    let _http = client::fake().with(METRICS, metrics());
    app.get("/metrics/explore/profit")
        .with_session(signed_in())
        .await
        .assert_not_found();
}

#[laravel::test]
async fn an_error_status_is_shown_as_an_error(app: Application) {
    let _http = client::fake().with(METRICS, 503);
    for (path, component) in [
        ("/metrics", "Metrics"),
        ("/metrics/explore/total_revenue", "MetricExplore"),
    ] {
        app.get(path)
            .with_session(signed_in())
            .await
            .assert_ok()
            .assert_inertia()
            .component(component)
            .equals("metrics", serde_json::Value::Null);
    }
}

#[laravel::test]
async fn a_question_and_its_answer_pass_unchanged(app: Application) {
    let asked = json!({ "metrics": ["total_revenue"], "grain": "day", "filters": [{ "values": ["S1", null] }] });
    let result = json!({ "total": ["1.00"], "line": [] });
    let http = client::fake().with("*/api/v1/metrics/query", result.clone());
    app.post("/metrics/query")
        .with_session(signed_in())
        .json(asked.clone())
        .await
        .assert_ok()
        .assert_exact_json(result);
    http.assert_sent(|r| r.method() == "POST" && r.data() == asked);
}

#[laravel::test]
async fn a_refusal_keeps_its_status_and_reason(app: Application) {
    let _http = client::fake().with(
        "*/api/v1/metrics/query",
        client::response()
            .status(422)
            .json(json!({ "code": "mixed_currencies", "detail": "The amounts are in EUR, USD." })),
    );
    app.post("/metrics/query")
        .with_session(signed_in())
        .json(json!({}))
        .await
        .assert_status(422)
        .assert_exact_json(
            json!({ "code": "mixed_currencies", "error": "The amounts are in EUR, USD." }),
        );
}

#[laravel::test]
async fn the_values_of_a_dimension(app: Application) {
    let values = json!({ "values": [{ "key": null, "label": null }], "truncated": false });
    let http = client::fake().with("*/api/v1/metrics/values*", values.clone());
    app.get("/metrics/values?dimension=gold.t.a%26b")
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_exact_json(values);
    http.assert_sent(|r| r.url().ends_with("?dimension=gold.t.a%26b"));
}
