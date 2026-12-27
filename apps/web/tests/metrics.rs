//! The Metrics page against a faked Control Plane.

use laravel::http::client;
use laravel::testing::prelude::*;

const METRICS: &str = "127.0.0.1:8090/api/v1/metrics";

#[laravel::test]
async fn the_metrics_show_the_control_planes_answer(app: Application) {
    let answer = json!({ "definitions": [], "source": null, "daily": [], "totals": [],
                         "truncated": false, "problems": [] });
    let http = client::fake().with(METRICS, answer.clone());
    app.get("/metrics")
        .with_session(json!({ "signed_in": true }))
        .await
        .assert_ok()
        .assert_inertia()
        .component("Metrics")
        .equals("metrics", answer)
        .equals("error", serde_json::Value::Null);
    http.assert_sent_count(1);
}

#[laravel::test]
async fn an_error_status_is_shown_as_an_error(app: Application) {
    let _http = client::fake().with(METRICS, 503);
    app.get("/metrics")
        .with_session(json!({ "signed_in": true }))
        .await
        .assert_ok()
        .assert_inertia()
        .component("Metrics")
        .equals("metrics", serde_json::Value::Null);
}
