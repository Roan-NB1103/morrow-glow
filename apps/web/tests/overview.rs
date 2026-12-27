//! The Overview page against a faked Control Plane: its answer, an error
//! status, invalid JSON and an unreachable Control Plane.

use laravel::http::client;
use laravel::testing::prelude::*;

const OVERVIEW: &str = "127.0.0.1:8090/api/v1/overview";

fn sample() -> serde_json::Value {
    json!({
        "environment": "playground",
        "layers": [{ "name": "bronze", "tables": 7 }, { "name": "silver", "tables": 8 }],
        "dbt": { "runs": 2, "last_run": null },
        "dlt": { "loads": 2, "pipelines": 1, "last_load": null },
        "problems": []
    })
}

#[laravel::test]
async fn the_overview_shows_the_control_planes_answer(app: Application) {
    let http = client::fake().with(OVERVIEW, sample());

    app.get("/overview")
        .with_session(json!({ "signed_in": true }))
        .await
        .assert_ok()
        .assert_inertia()
        .component("Overview")
        .equals("overview", sample())
        .equals("error", serde_json::Value::Null)
        .equals("source", "http://127.0.0.1:8090/api/v1/overview");

    http.assert_sent_count(1);
}

#[laravel::test]
async fn an_error_status_is_shown_as_an_error(app: Application) {
    let _http = client::fake().with(OVERVIEW, 503);

    app.get("/overview")
        .with_session(json!({ "signed_in": true }))
        .await
        .assert_ok()
        .assert_inertia()
        .equals("overview", serde_json::Value::Null)
        .satisfies("error", |error: String| error.contains("503"));
}

#[laravel::test]
async fn invalid_json_is_shown_as_an_error(app: Application) {
    let _http = client::fake().with(OVERVIEW, "not json");

    app.get("/overview")
        .with_session(json!({ "signed_in": true }))
        .await
        .assert_inertia()
        .equals("overview", serde_json::Value::Null)
        .satisfies("error", |error: String| error.contains("invalid JSON"));
}

#[laravel::test]
async fn an_unreachable_control_plane_is_shown_as_an_error(app: Application) {
    let _http = client::fake().with(OVERVIEW, client::failed_connection());

    app.get("/overview")
        .with_session(json!({ "signed_in": true }))
        .await
        .assert_inertia()
        .equals("overview", serde_json::Value::Null)
        .satisfies("error", |error: String| error.contains("not reachable"));
}
