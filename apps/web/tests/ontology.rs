//! The Ontology page against a faked Control Plane.

use laravel::http::client;
use laravel::testing::prelude::*;

const ONTOLOGY: &str = "127.0.0.1:8090/api/v1/ontology";

#[laravel::test]
async fn the_ontology_shows_the_control_planes_answer(app: Application) {
    let answer = json!({ "engine": null, "ontology": null, "classes": [], "properties": [],
                         "problems": ["the ontology is not configured"] });
    let http = client::fake().with(ONTOLOGY, answer.clone());
    app.get("/ontology")
        .with_session(json!({ "signed_in": true }))
        .await
        .assert_ok()
        .assert_inertia()
        .component("Ontology")
        .equals("ontology", answer)
        .equals("error", serde_json::Value::Null);
    http.assert_sent_count(1);
}

#[laravel::test]
async fn an_unreachable_control_plane_is_shown_as_an_error(app: Application) {
    let _http = client::fake().with(ONTOLOGY, client::failed_connection());
    app.get("/ontology")
        .with_session(json!({ "signed_in": true }))
        .await
        .assert_ok()
        .assert_inertia()
        .component("Ontology")
        .equals("ontology", serde_json::Value::Null);
}
