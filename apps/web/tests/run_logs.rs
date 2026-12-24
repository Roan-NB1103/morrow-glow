//! A run's detail page and its log routes against a faked Control Plane:
//! the cursor goes through encoded, a malformed parameter never reaches the
//! Control Plane, and the Control Plane's 404 passes through.

use laravel::http::client;

use laravel::testing::prelude::*;

const RUN: &str = "0f8c3f1e-5b8a-4c1e-9a43-2a1b3c4d5e6f";

fn signed_in() -> serde_json::Value {
    json!({ "signed_in": true })
}

#[laravel::test]
async fn the_run_page_shows_the_run(app: Application) {
    let run = json!({ "id": RUN, "status": "started" });
    let http = client::fake().with(&format!("*/api/v1/runs/{RUN}"), run.clone());
    app.get(&format!("/pipelines/runs/{RUN}"))
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_inertia()
        .component("PipelineRun")
        .equals("id", json!(RUN))
        .equals("run", run)
        .equals("error", serde_json::Value::Null);
    http.assert_sent_count(1);
}

#[laravel::test]
async fn events_are_read_after_the_cursor_it_was_given(app: Application) {
    let page =
        json!({ "status": "started", "events": [], "cursor": "eyJ0+c/s=", "has_more": false });
    let http = client::fake().with("*/events*", page.clone());
    app.get(&format!(
        "/pipelines/runs/{RUN}/events?after=eyJ0%2Bc%2Fs%3D&limit=50"
    ))
    .with_session(signed_in())
    .await
    .assert_ok()
    .assert_exact_json(page);
    http.assert_sent(|r| {
        r.method() == "GET"
            && r.url().ends_with(&format!(
                "/api/v1/runs/{RUN}/events?limit=50&after=eyJ0%2Bc%2Fs%3D"
            ))
            && r.has_header("authorization", &format!("Bearer {}", app::testing::TOKEN))
    });
}

#[laravel::test]
async fn output_is_read_by_file_and_cursor(app: Application) {
    let out = json!({ "file": "dbt", "stdout": "ok\n", "stderr": "", "cursor": "3:0" });
    let http = client::fake().with("*/output*", out.clone());
    app.get(&format!(
        "/pipelines/runs/{RUN}/output?file=dbt&cursor=1%3A0"
    ))
    .with_session(signed_in())
    .await
    .assert_ok()
    .assert_exact_json(out);
    http.assert_sent(|r| {
        r.url()
            .ends_with(&format!("/api/v1/runs/{RUN}/output?file=dbt&cursor=1%3A0"))
    });
}

#[laravel::test]
async fn malformed_log_parameters_never_reach_the_control_plane(app: Application) {
    let http = client::fake();
    for path in [
        format!("/pipelines/runs/{RUN}/events?after=a%20b"),
        format!("/pipelines/runs/{RUN}/output"),
        format!("/pipelines/runs/{RUN}/output?file=..%2Fsecrets"),
        format!("/pipelines/runs/{RUN}/output?file=dbt&cursor=%7B%7D"),
    ] {
        app.get(&path)
            .with_session(signed_in())
            .await
            .assert_status(400);
    }
    app.get("/pipelines/runs/not-a-run/events")
        .with_session(signed_in())
        .await
        .assert_status(404);
    http.assert_sent_count(0);
}

#[laravel::test]
async fn the_control_planes_not_found_passes_through(app: Application) {
    let _http = client::fake().with(
        "*/events*",
        client::response()
            .status(404)
            .json(json!({ "detail": "No run has this id." })),
    );
    app.get(&format!("/pipelines/runs/{RUN}/events"))
        .with_session(signed_in())
        .await
        .assert_status(404)
        .assert_json_path(
            "error",
            "the Control Plane answered 404 Not Found: No run has this id.",
        );
}

#[laravel::test]
async fn the_logs_need_sign_in(app: Application) {
    let http = client::fake();
    app.get(&format!("/pipelines/runs/{RUN}/events"))
        .await
        .assert_redirect_to("/sign-in");
    http.assert_sent_count(0);
}
