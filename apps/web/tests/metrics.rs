//! The Metrics pages against a faked Control Plane: the definitions reach the
//! pages, a question and its answer pass through unchanged, and so does the
//! reason of a refusal.

use laravel::http::client;
use laravel::testing::prelude::*;

const METRICS: &str = "127.0.0.1:8090/api/v1/metrics";

fn signed_in() -> serde_json::Value {
    json!({ "signed_in": true })
}

const CHARTS: &str = "127.0.0.1:8090/api/v1/metrics/charts";
const TABLES: &str = "127.0.0.1:8090/api/v1/metrics/tables";

fn charts() -> serde_json::Value {
    json!({ "charts": [{ "id": "0123456789ab", "name": "Mine" }] })
}

fn tables() -> serde_json::Value {
    json!({ "tables": [
        { "table": "gold.mine", "declared": false, "built": true },
        { "table": "gold.dim_store", "declared": true, "built": true },
    ] })
}

fn metrics() -> serde_json::Value {
    json!({ "metrics": [{ "name": "total_revenue", "label": "Total revenue" }] })
}

#[laravel::test]
async fn the_definitions_reach_the_pages(app: Application) {
    let http = client::fake()
        .with(METRICS, metrics())
        .with(CHARTS, charts());
    app.get("/metrics")
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_inertia()
        .component("Metrics")
        .equals("metrics", metrics())
        .equals("charts", charts())
        .equals("error", serde_json::Value::Null);
    app.get("/metrics/explore/total_revenue?period=last30&by=gold.dim_store.store_id")
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_inertia()
        .component("MetricExplore")
        .equals("metrics", metrics())
        .equals("metric", "total_revenue");
    http.assert_sent_count(4);
}

#[laravel::test]
async fn an_unknown_metric_is_not_found(app: Application) {
    let _http = client::fake()
        .with(METRICS, metrics())
        .with(CHARTS, charts())
        .with(TABLES, tables());
    for path in [
        "/metrics/explore/profit",
        "/metrics/define/profit",
        "/metrics/charts/ffffffffffff",
        "/metrics/tables/gold/gone",
    ] {
        app.get(path)
            .with_session(signed_in())
            .await
            .assert_not_found();
    }
}

#[laravel::test]
async fn an_error_status_is_shown_as_an_error(app: Application) {
    let _http = client::fake()
        .with(METRICS, 503)
        .with(CHARTS, 503)
        .with(TABLES, 503);
    for (path, component) in [
        ("/metrics", "Metrics"),
        ("/metrics/explore/total_revenue", "MetricExplore"),
        ("/metrics/charts/0123456789ab", "MetricChart"),
        ("/metrics/define", "MetricDefine"),
        ("/metrics/tables/gold/mine", "TableMeaning"),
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

#[laravel::test]
async fn the_forms_get_the_tables_and_a_proposal(app: Application) {
    let proposal = json!({ "table": "gold.mine", "keys": ["id"] });
    let http = client::fake()
        .with(METRICS, metrics())
        .with(CHARTS, charts())
        .with(TABLES, tables())
        .with(&format!("{TABLES}/gold/mine"), proposal.clone());
    for path in ["/metrics/define", "/metrics/define/total_revenue"] {
        app.get(path)
            .with_session(signed_in())
            .await
            .assert_ok()
            .assert_inertia()
            .component("MetricDefine")
            .equals("metrics", metrics())
            .equals("tables", tables());
    }
    app.get("/metrics/tables")
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_inertia()
        .component("TableMeanings")
        .equals("tables", tables());
    http.assert_sent_count(5);
    // Only a table that a person can say something about is read for a proposal.
    for (path, expected) in [
        ("/metrics/tables/gold/mine", proposal),
        ("/metrics/tables/gold/dim_store", serde_json::Value::Null),
    ] {
        app.get(path)
            .with_session(signed_in())
            .await
            .assert_ok()
            .assert_inertia()
            .component("TableMeaning")
            .equals("proposal", expected)
            .equals("charts", charts());
    }
    http.assert_sent_count(12);
}

#[laravel::test]
async fn what_a_person_saves_passes_unchanged(app: Application) {
    let asked = json!({ "label": "Mine", "version": null });
    let stored = json!({ "name": "mine" });
    let http = client::fake().with("*/api/v1/metrics/*", stored.clone());
    for path in [
        "/metrics/definitions/mine",
        "/metrics/tables/gold/mine",
        "/metrics/charts/0123456789ab",
    ] {
        app.put(path)
            .with_session(signed_in())
            .json(asked.clone())
            .await
            .assert_ok()
            .assert_exact_json(stored.clone());
        let to = format!("/api/v1{path}");
        http.assert_sent(|r| r.method() == "PUT" && r.url().ends_with(&to) && r.data() == asked);
        app.delete(path)
            .with_session(signed_in())
            .await
            .assert_ok()
            .assert_exact_json(stored.clone());
        http.assert_sent(|r| r.method() == "DELETE" && r.url().ends_with(&to));
    }
    app.post("/metrics/charts")
        .with_session(signed_in())
        .json(asked.clone())
        .await
        .assert_ok();
    http.assert_sent(|r| r.method() == "POST" && r.url().ends_with("/charts"));
    // A name cannot lead to another route.
    app.delete("/metrics/definitions/..%2Fcharts%2F0123456789ab")
        .with_session(signed_in())
        .await;
    app.delete("/metrics/tables/%2e%2e/charts")
        .with_session(signed_in())
        .await;
    http.assert_sent(|r| r.url().ends_with("/metrics/tables/-/charts"));
    http.assert_not_sent(|r| r.url().contains("../"));
}

#[laravel::test]
async fn another_tabs_change_is_told(app: Application) {
    let _http = client::fake().with(
        "*/api/v1/metrics/definitions/mine",
        client::response()
            .status(409)
            .json(json!({ "code": "changed_meanwhile", "detail": "Changed since." })),
    );
    app.put("/metrics/definitions/mine")
        .with_session(signed_in())
        .json(json!({}))
        .await
        .assert_status(409)
        .assert_exact_json(json!({ "code": "changed_meanwhile", "error": "Changed since." }));
}

#[laravel::test]
async fn empty_texts_and_spaces_stay_as_written(app: Application) {
    let http = client::fake().with("*/api/v1/metrics/*", json!({}));
    let filters =
        json!([{ "dimension": "gold.t.a", "operator": "any_of", "values": ["", " a ", null] }]);
    let metric = json!({ "label": "Mine", "description": "", "filters": filters });
    app.put("/metrics/definitions/mine")
        .with_session(signed_in())
        .json(metric.clone())
        .await
        .assert_ok();
    http.assert_sent(|sent| sent.data() == metric);
    let question = json!({ "metric": "mine", "filters": filters });
    app.post("/metrics/query")
        .with_session(signed_in())
        .json(question.clone())
        .await
        .assert_ok();
    http.assert_sent(|sent| sent.data() == question);
}
