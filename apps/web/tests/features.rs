//! The optional features, which every page reads from the web app.

use laravel::http::client;
use laravel::testing::prelude::*;

#[laravel::test]
async fn the_features_are_passed_on_to_a_signed_in_person(app: Application) {
    let features =
        json!({ "features": [{ "name": "ontology", "state": "installing", "percent": 42 }] });
    let http = client::fake().with("*/api/v1/features", features.clone());
    app.get("/features").await.assert_redirect_to("/sign-in");
    http.assert_nothing_sent();
    app.get("/features")
        .with_session(json!({ "signed_in": true }))
        .await
        .assert_ok()
        .assert_json(features);
}
