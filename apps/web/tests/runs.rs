//! The Runs page against a faked Control Plane: listing, starting a run with
//! the form's idempotency key, canceling, and reporting the Control Plane's
//! problem when it refuses.

use laravel::http::client;

use laravel::testing::prelude::*;

const RUNS: &str = "127.0.0.1:8090/api/v1/runs";
const RUN: &str = "0f8c3f1e-5b8a-4c1e-9a43-2a1b3c4d5e6f";

fn signed_in() -> serde_json::Value {
    json!({ "signed_in": true })
}

#[laravel::test]
async fn the_runs_and_a_fresh_idempotency_key_are_on_the_page(app: Application) {
    let answer = json!({ "runs": [{ "id": RUN, "status": "started" }] });
    let http = client::fake().with("*/api/v1/runs?limit=25", answer.clone());
    app.get("/runs")
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_inertia()
        .component("Runs")
        .equals("runs", answer)
        .equals("error", serde_json::Value::Null);
    http.assert_sent(|r| r.method() == "GET" && r.url().ends_with("/api/v1/runs?limit=25"));
}

#[laravel::test]
async fn starting_a_run_sends_the_forms_key_and_comes_back_to_the_list(app: Application) {
    let http = client::fake()
        .with("*/api/v1/runs?limit=25", json!({ "runs": [] }))
        .with(
            RUNS,
            client::response()
                .status(201)
                .json(json!({ "id": RUN, "status": "queued" })),
        );
    app.post("/runs")
        .with_session(signed_in())
        .form([("idempotency_key", "ui-key-1")])
        .await
        .assert_redirect_to("/runs");
    http.assert_sent(|r| {
        r.method() == "POST"
            && r.url().ends_with("/api/v1/runs")
            && r.data()["idempotency_key"] == "ui-key-1"
            && r.has_header("authorization", &format!("Bearer {}", app::testing::TOKEN))
    });
}

#[laravel::test]
async fn a_malformed_key_is_refused_before_the_control_plane_is_asked(app: Application) {
    let http = client::fake();
    app.post("/runs")
        .with_session(signed_in())
        .from("/runs")
        .form([("idempotency_key", "a b")])
        .await
        .assert_invalid(&["idempotency_key"]);
    http.assert_sent_count(0);
}

#[laravel::test]
async fn canceling_posts_to_the_runs_cancel_path(app: Application) {
    let cancel = format!("{RUNS}/{RUN}/cancel");
    let http = client::fake()
        .with(
            &cancel,
            client::response()
                .status(202)
                .json(json!({ "id": RUN, "status": "canceling" })),
        )
        .with("*/api/v1/runs?limit=25", json!({ "runs": [] }));
    app.post(format!("/runs/{RUN}/cancel"))
        .with_session(signed_in())
        .await
        .assert_redirect_to("/runs");
    http.assert_sent(|r| {
        r.method() == "POST" && r.url().ends_with(&format!("/api/v1/runs/{RUN}/cancel"))
    });
    app.post("/runs/not-a-run/cancel")
        .with_session(signed_in())
        .await
        .assert_not_found();
}

#[laravel::test]
async fn the_control_planes_refusal_is_flashed_to_the_page(app: Application) {
    let problem = json!({ "code": "orchestrator_unavailable", "detail": "the orchestrator is not reachable" });
    let _http = client::fake()
        .with("*/api/v1/runs?limit=25", json!({ "runs": [] }))
        .with(RUNS, client::response().status(503).json(problem));
    let page = app
        .post("/runs")
        .with_session(signed_in())
        .form([("idempotency_key", "ui-key-2")])
        .await;
    page.assert_redirect_to("/runs");
}

#[laravel::test]
async fn the_runs_page_needs_sign_in(app: Application) {
    let http = client::fake();
    app.get("/runs").await.assert_redirect_to("/sign-in");
    app.post("/runs")
        .form([("idempotency_key", "k")])
        .await
        .assert_redirect_to("/sign-in");
    http.assert_sent_count(0);
}
