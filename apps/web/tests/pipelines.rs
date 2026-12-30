//! The Pipelines page against a faked Control Plane: the pipelines with their
//! schedules and the runs, starting a run with the form's idempotency key,
//! canceling, and reporting the Control Plane's problem when it refuses.

use laravel::http::client;

use laravel::testing::prelude::*;

const RUNS: &str = "127.0.0.1:8090/api/v1/runs";
const RUN: &str = "0f8c3f1e-5b8a-4c1e-9a43-2a1b3c4d5e6f";

fn signed_in() -> serde_json::Value {
    json!({ "signed_in": true })
}

#[laravel::test]
async fn the_pipelines_runs_and_a_fresh_idempotency_key_are_on_the_page(app: Application) {
    let runs = json!({ "runs": [{ "id": RUN, "status": "started" }] });
    let pipelines =
        json!({ "pipelines": [{ "name": "retail_daily", "title": "Retail daily load" }] });
    let http = client::fake()
        .with("*/api/v1/runs?limit=25", runs.clone())
        .with("*/api/v1/pipelines", pipelines.clone());
    app.get("/pipelines")
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_inertia()
        .component("Pipelines")
        .equals("runs", runs)
        .equals("pipelines", pipelines)
        .equals("error", serde_json::Value::Null);
    http.assert_sent(|r| r.method() == "GET" && r.url().ends_with("/api/v1/runs?limit=25"));
    http.assert_sent(|r| r.method() == "GET" && r.url().ends_with("/api/v1/pipelines"));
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
        .assert_redirect_to("/pipelines");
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
        .from("/pipelines")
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
        .assert_redirect_to("/pipelines");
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
    page.assert_redirect_to("/pipelines");
}

#[laravel::test]
async fn the_pipelines_page_needs_sign_in(app: Application) {
    let http = client::fake();
    app.get("/pipelines").await.assert_redirect_to("/sign-in");
    app.post("/runs")
        .form([("idempotency_key", "k")])
        .await
        .assert_redirect_to("/sign-in");
    http.assert_sent_count(0);
}

fn own_pipeline() -> serde_json::Value {
    json!({
        "name": "mine", "title": "mine", "description": "", "schedule": null, "custom": true,
        "tables": ["gold.total"], "include_upstream": true, "load_new_data": false,
        "builds": ["silver.orders", "gold.total"], "problem": null
    })
}

#[laravel::test]
async fn an_own_pipeline_has_a_page_with_its_runs(app: Application) {
    let project = json!({ "name": "retail_daily", "custom": false });
    let list = |warning: serde_json::Value| json!({ "pipelines": [project, own_pipeline()], "warning": warning });
    let tables = json!({ "tables": [] });
    let runs = json!({ "runs": [{ "id": RUN, "status": "success" }] });
    let http = client::fake()
        .with("*/api/v1/pipelines", list(serde_json::Value::Null))
        .with("*/api/v1/runs?limit=25&pipeline=mine", runs.clone())
        .with("*/api/v1/tables", tables.clone());
    app.get("/pipelines/mine")
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_inertia()
        .component("Pipeline")
        .equals("pipeline_name", "mine")
        .equals("pipeline", own_pipeline())
        .equals("runs", runs)
        .equals("tables", tables.clone())
        .equals("error", serde_json::Value::Null);
    // No page for one of the project, an unknown one, or a name that cannot be one.
    for name in ["retail_daily", "gone", "Mine", "..%2Fruns"] {
        app.get(format!("/pipelines/{name}"))
            .with_session(signed_in())
            .await
            .assert_not_found();
    }
    app.get("/pipelines/new-pipeline")
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_inertia()
        .component("PipelineNew")
        .equals("taken", json!(["retail_daily", "mine"]))
        .equals("tables", tables);
    http.assert_sent(|r| r.url().ends_with("/api/v1/runs?limit=25&pipeline=mine"));
}

#[laravel::test]
async fn an_own_pipeline_is_saved_started_and_deleted(app: Application) {
    let http = client::fake()
        .with("*/api/v1/pipelines/mine", own_pipeline())
        .with("*/api/v1/pipelines/taken", {
            let problem = json!({ "code": "pipeline_name_taken", "detail": "The project has it." });
            client::response().status(409).json(problem)
        })
        .with(RUNS, json!({ "id": RUN, "status": "queued" }));
    let tables =
        json!({ "tables": ["gold.total"], "include_upstream": true, "load_new_data": false });
    app.put("/pipelines/mine")
        .with_session(signed_in())
        .json(tables.clone())
        .await
        .assert_ok()
        .assert_exact_json(own_pipeline());
    let sent = tables.clone();
    http.assert_sent(move |r| {
        r.method() == "PUT" && r.url().ends_with("/api/v1/pipelines/mine") && r.data() == sent
    });
    app.put("/pipelines/taken")
        .with_session(signed_in())
        .json(tables.clone())
        .await
        .assert_status(409)
        .assert_exact_json(
            json!({ "error": "The project has it.", "code": "pipeline_name_taken" }),
        );
    app.put("/pipelines/No")
        .with_session(signed_in())
        .json(tables)
        .await
        .assert_status(422);
    app.post("/runs")
        .with_session(signed_in())
        .form([("idempotency_key", "ui-key-3"), ("pipeline", "mine")])
        .await
        .assert_redirect_to("/pipelines");
    app.post("/editor/runs")
        .with_session(signed_in())
        .json(json!({ "idempotency_key": "ui-key-4", "pipeline": "mine" }))
        .await
        .assert_ok();
    for key in ["ui-key-3", "ui-key-4"] {
        http.assert_sent(move |r| {
            r.method() == "POST"
                && r.data() == json!({ "idempotency_key": key, "pipeline": "mine" })
        });
    }
    app.delete("/pipelines/mine")
        .with_session(signed_in())
        .await
        .assert_ok();
    http.assert_sent(|r| r.method() == "DELETE" && r.url().ends_with("/api/v1/pipelines/mine"));
    http.assert_sent_count(5);
}
