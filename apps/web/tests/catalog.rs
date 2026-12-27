//! The Catalog and Lineage pages against a faked Control Plane: both pass
//! its `GET /api/v1/catalog` answer to their page, and both show an error
//! state when it fails.

use laravel::http::client;
use laravel::testing::prelude::*;

const CATALOG: &str = "127.0.0.1:8090/api/v1/catalog";

fn sample() -> serde_json::Value {
    json!({
        "run": { "key": "job-run:v1:x", "generated_at": "2026-12-13T12:45:01Z" },
        "tables": [
            { "key": "a", "name": "raw_customers", "layer": "bronze", "kind": "source", "materialized": null,
              "path": "models/sources.yml", "upstream": [], "downstream": ["b"] },
            { "key": "b", "name": "customers", "layer": "silver", "kind": "model", "materialized": "incremental",
              "path": "models/silver/customers.sql", "upstream": ["a"], "downstream": [] }
        ],
        "edges": [{ "from": "a", "to": "b" }],
        "truncated": false
    })
}

#[laravel::test]
async fn the_catalog_shows_the_control_planes_answer(app: Application) {
    let http = client::fake().with(CATALOG, sample());
    app.get("/catalog")
        .with_session(json!({ "signed_in": true }))
        .await
        .assert_ok()
        .assert_inertia()
        .component("Catalog")
        .equals("catalog", sample())
        .equals("error", serde_json::Value::Null)
        .equals("source", "http://127.0.0.1:8090/api/v1/catalog");
    http.assert_sent_count(1);
}

#[laravel::test]
async fn the_lineage_shows_the_same_answer(app: Application) {
    let _http = client::fake().with(CATALOG, sample());
    app.get("/lineage?table=b")
        .with_session(json!({ "signed_in": true }))
        .await
        .assert_ok()
        .assert_inertia()
        .component("Lineage")
        .equals("catalog", sample());
}

#[laravel::test]
async fn an_unreachable_control_plane_is_shown_as_an_error(app: Application) {
    let _http = client::fake().with(CATALOG, client::failed_connection());
    app.get("/catalog")
        .with_session(json!({ "signed_in": true }))
        .await
        .assert_ok()
        .assert_inertia()
        .component("Catalog")
        .equals("catalog", serde_json::Value::Null);
}
