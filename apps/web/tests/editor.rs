//! The model editor against a faked Control Plane: the lists reach the page,
//! the page's JSON routes pass requests on and answers back, a refusal keeps
//! its status and reason, and a malformed request goes no further.

use laravel::http::client;

use laravel::testing::prelude::*;

const RUN: &str = "0f8c3f1e-5b8a-4c1e-9a43-2a1b3c4d5e6f";
const SQL: &str = "\n\nselect 1 as one -- first\n";

fn signed_in() -> serde_json::Value {
    json!({ "signed_in": true })
}

fn bearer() -> String {
    format!("Bearer {}", app::testing::TOKEN)
}

#[laravel::test]
async fn the_models_and_tables_are_on_the_page(app: Application) {
    // The same name in two schemas stays two models and two tables.
    let model = |schema: &str, custom: bool, reads: &str| {
        json!({
            "schema": schema, "name": "orders", "custom": custom, "sql": "select 1",
            "depends_on": [reads], "problem": null
        })
    };
    let models = json!({ "models": [
        model("silver", false, "bronze.raw_orders"),
        model("gold", true, "silver.orders"),
    ] });
    let tables = json!({ "tables": [
        { "schema": "silver", "name": "orders", "kind": "model", "columns": [{ "name": "id", "type": "BIGINT" }] },
        { "schema": "gold", "name": "orders", "kind": "saved", "columns": null },
        { "schema": "bronze", "name": "raw_orders", "kind": "source", "columns": null },
    ] });
    let _http = client::fake()
        .with("*/api/v1/models", models.clone())
        .with("*/api/v1/tables", tables.clone());
    app.get("/editor")
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_inertia()
        .component("Editor")
        .equals("models", models)
        .equals("error", serde_json::Value::Null)
        .equals("tables", tables)
        .equals("tables_error", serde_json::Value::Null);
}

#[laravel::test]
async fn a_list_that_cannot_be_read_is_null_with_its_reason(app: Application) {
    let models = json!({ "models": [] });
    let tables = json!({ "tables": [] });
    let refused = || {
        client::response()
            .status(503)
            .json(json!({ "code": "editor_unavailable", "detail": "The editor is starting." }))
    };
    let reason = "the Control Plane answered 503 Service Unavailable: The editor is starting.";
    {
        let _http = client::fake()
            .with("*/api/v1/models", models.clone())
            .with("*/api/v1/tables", refused());
        app.get("/editor")
            .with_session(signed_in())
            .await
            .assert_ok()
            .assert_inertia()
            .equals("models", models)
            .equals("error", serde_json::Value::Null)
            .equals("tables", serde_json::Value::Null)
            .equals("tables_error", reason);
    }
    let _http = client::fake()
        .with("*/api/v1/models", refused())
        .with("*/api/v1/tables", tables.clone());
    app.get("/editor")
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_inertia()
        .equals("models", serde_json::Value::Null)
        .equals("error", reason)
        .equals("tables", tables)
        .equals("tables_error", serde_json::Value::Null);
}

#[laravel::test]
async fn a_query_goes_through_as_it_was_written(app: Application) {
    let result = json!({
        "columns": [{ "name": "one", "type": "INTEGER" }],
        "rows": [[1]],
        "truncated": false,
        "compiled_sql": SQL,
        "elapsed_ms": 12,
        "warnings": [
            {
                "code": "schema_missing", "message": "Write the schema.", "line": 3, "column": 8,
                "name": "raw_returns", "replacement": "bronze.raw_returns"
            },
            {
                "code": "reads_bronze", "message": "Totals are too high.", "line": 3, "column": 8,
                "name": "raw_returns", "replacement": null
            }
        ],
        "model": {
            "schema": "gold", "depends_on": ["bronze.raw_returns"],
            "problem": "SQL that reads bronze.raw_returns cannot be saved."
        }
    });
    let http = client::fake().with("*/api/v1/query", result.clone());
    app.post("/editor/query")
        .with_session(signed_in())
        .json(json!({ "sql": SQL }))
        .await
        .assert_ok()
        .assert_exact_json(result);
    http.assert_sent(|r| {
        r.method() == "POST"
            && r.url().ends_with("/api/v1/query")
            && r.data()["sql"] == SQL
            && r.has_header("authorization", &bearer())
    });
}

#[laravel::test]
async fn a_refusal_keeps_its_status_code_and_reason(app: Application) {
    for (sent, answered) in [
        (400, 400),
        (404, 404),
        (409, 409),
        (422, 422),
        (401, 502),
        (500, 502),
        (503, 502),
    ] {
        let _http = client::fake().with(
            "*/api/v1/query",
            client::response()
                .status(sent)
                .json(json!({ "code": "some_code", "detail": "LINE 1: selec" })),
        );
        app.post("/editor/query")
            .with_session(signed_in())
            .json(json!({ "sql": "selec" }))
            .await
            .assert_status(answered)
            .assert_exact_json(json!({ "error": "LINE 1: selec", "code": "some_code" }));
    }
}

#[laravel::test]
async fn saving_and_deleting_use_the_models_schema_and_name(app: Application) {
    for schema in ["silver", "gold"] {
        let page = format!("/editor/models/{schema}/orders");
        let path = format!("/api/v1/models/{schema}/orders");
        let answer =
            json!({ "schema": schema, "name": "orders", "depends_on": ["silver.payments"] });
        let http = client::fake().with(&format!("*{path}"), answer.clone());
        app.put(&page)
            .with_session(signed_in())
            .json(json!({ "sql": SQL }))
            .await
            .assert_ok()
            .assert_exact_json(answer);
        app.delete(&page)
            .with_session(signed_in())
            .await
            .assert_ok();
        http.assert_sent(|r| {
            r.method() == "PUT"
                && r.url().ends_with(&path)
                && r.data()["sql"] == SQL
                && r.has_header("authorization", &bearer())
        });
        http.assert_sent(|r| {
            r.method() == "DELETE"
                && r.url().ends_with(&path)
                && r.has_header("authorization", &bearer())
        });
    }
}

#[laravel::test]
async fn a_run_is_started_with_the_pages_key_and_watched(app: Application) {
    let run = json!({ "id": RUN, "status": "queued" });
    let http = client::fake()
        .with(
            "*/api/v1/runs",
            client::response().status(201).json(run.clone()),
        )
        .with(&format!("*/api/v1/runs/{RUN}"), run.clone());
    for body in [
        json!({ "idempotency_key": "ed-1", "model": "silver.orders" }),
        json!({ "idempotency_key": "ed-2" }),
    ] {
        app.post("/editor/runs")
            .with_session(signed_in())
            .json(body.clone())
            .await
            .assert_ok()
            .assert_json_path("id", RUN);
        http.assert_sent(|r| r.method() == "POST" && r.data() == body);
    }
    app.get(format!("/editor/runs/{RUN}"))
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_exact_json(run);
}

#[laravel::test]
async fn every_page_can_read_the_runs_and_cancel_one(app: Application) {
    let run = json!({ "id": RUN, "status": "canceling" });
    let http = client::fake()
        .with(
            &format!("*/api/v1/runs/{RUN}/cancel"),
            client::response().status(202).json(run.clone()),
        )
        .with("*/api/v1/runs?limit=10", json!({ "runs": [run.clone()] }));
    app.get("/activity")
        .with_session(signed_in())
        .await
        .assert_ok()
        .assert_exact_json(json!({ "runs": [run.clone()] }));
    app.post(format!("/activity/runs/{RUN}/cancel"))
        .with_session(signed_in())
        .json(json!({}))
        .await
        .assert_ok()
        .assert_exact_json(run);
    http.assert_sent_count(2);
    app.post("/activity/runs/not-a-run/cancel")
        .with_session(signed_in())
        .json(json!({}))
        .await
        .assert_not_found();
    app.get("/activity").await.assert_redirect_to("/sign-in");
    http.assert_sent_count(2);
}

#[laravel::test]
async fn malformed_requests_never_reach_the_control_plane(app: Application) {
    let http = client::fake();
    let limit = usize::try_from(morrow_glow_defaults::MODEL_SQL_MAX_BYTES).unwrap();
    app.post("/editor/query")
        .with_session(signed_in())
        .json(json!({ "sql": "x".repeat(limit + 1) }))
        .await
        .assert_status(422)
        .assert_json_path("error", "The SQL has more than 65536 bytes.");
    let too_long = "x".repeat(morrow_glow_defaults::MODEL_NAME_MAX_CHARS + 1);
    for name in ["Daily", "1st", "a-b", "a%2Fb", "..%2Fruns", &too_long] {
        app.put(format!("/editor/models/gold/{name}"))
            .with_session(signed_in())
            .json(json!({ "sql": "select 1" }))
            .await
            .assert_status(422)
            .assert_json_path("code", "invalid_name");
    }
    // Bronze holds loaded data, and no other schema holds models.
    for schema in ["bronze", "Gold", "..%2Fruns"] {
        let path = format!("/editor/models/{schema}/orders");
        for request in [
            app.put(&path).json(json!({ "sql": "select 1" })),
            app.delete(&path),
        ] {
            request
                .with_session(signed_in())
                .await
                .assert_status(422)
                .assert_json_path("code", "invalid_schema");
        }
    }
    for body in [
        json!({ "idempotency_key": "a b" }),
        json!({ "idempotency_key": "ed-1", "model": "gold.../x" }),
        json!({ "idempotency_key": "ed-1", "model": "orders" }),
        json!({ "idempotency_key": "ed-1", "model": "bronze.orders" }),
        json!({ "idempotency_key": "ed-1", "model": "lake.gold.orders" }),
    ] {
        app.post("/editor/runs")
            .with_session(signed_in())
            .json(body)
            .await
            .assert_status(422);
    }
    app.get("/editor/runs/not-a-run")
        .with_session(signed_in())
        .await
        .assert_not_found();
    http.assert_sent_count(0);
}

#[laravel::test]
async fn another_site_cannot_use_the_routes(app: Application) {
    let http = client::fake();
    let model = "/editor/models/gold/orders";
    for request in [
        app.post("/editor/query").json(json!({ "sql": "select 1" })),
        app.put(model).json(json!({ "sql": "select 1" })),
        app.delete(model),
        app.post("/editor/runs")
            .json(json!({ "idempotency_key": "ed-1" })),
    ] {
        request
            .with_session(signed_in())
            .header("sec-fetch-site", "cross-site")
            .await
            .assert_status(403)
            .assert_header("x-csrf-error", "token-mismatch");
    }
    http.assert_sent_count(0);
}

#[laravel::test]
async fn the_routes_need_sign_in(app: Application) {
    let http = client::fake();
    let model = "/editor/models/gold/orders";
    for request in [
        app.post("/editor/query").json(json!({ "sql": "select 1" })),
        app.put(model).json(json!({ "sql": "select 1" })),
        app.delete(model),
        app.post("/editor/runs")
            .json(json!({ "idempotency_key": "ed-1" })),
        app.get(format!("/editor/runs/{RUN}")),
    ] {
        request.await.assert_redirect_to("/sign-in");
    }
    http.assert_sent_count(0);
}

#[laravel::test]
async fn a_draft_and_a_key_go_through(app: Application) {
    let draft = json!({ "name": "my_orders", "key": ["order_id"], "sql": SQL });
    let http = client::fake()
        .with("*/api/v1/models/draft", draft.clone())
        .with(
            "*/api/v1/models/silver/my_orders",
            json!({ "name": "my_orders" }),
        );
    app.post("/editor/draft")
        .with_session(signed_in())
        .json(json!({ "table": "bronze.raw_orders" }))
        .await
        .assert_ok()
        .assert_exact_json(draft);
    app.put("/editor/models/silver/my_orders")
        .with_session(signed_in())
        .json(json!({ "sql": SQL, "key": ["order_id"] }))
        .await
        .assert_ok();
    http.assert_sent(|r| r.data() == json!({ "table": "bronze.raw_orders" }));
    http.assert_sent(|r| r.data() == json!({ "sql": SQL, "key": ["order_id"] }));
}
