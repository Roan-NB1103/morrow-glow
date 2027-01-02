//! Routes outside the pages: the start page, the health check, unknown paths,
//! and access control of the local mode (sign-in, sign-out, host check).

use app::testing::TOKEN;
use laravel::http::client;
use laravel::testing::prelude::*;

fn signed_in() -> serde_json::Value {
    json!({ "signed_in": true })
}

#[laravel::test]
async fn the_start_page_redirects_to_the_overview(app: Application) {
    app.get("/")
        .with_session(signed_in())
        .await
        .assert_redirect_to("/overview");
}

#[laravel::test]
async fn the_health_check_answers(app: Application) {
    app.get("/up").await.assert_ok();
}

#[laravel::test]
async fn an_unknown_path_shows_the_error_page(app: Application) {
    app.get("/no-such-page")
        .await
        .assert_not_found()
        .assert_inertia()
        .component("Error")
        .equals("error.status", 404)
        .equals("name", "morrow-glow");
}

#[laravel::test]
async fn every_page_needs_a_signed_in_session(app: Application) {
    let http = client::fake();
    for page in [
        "/",
        "/overview",
        "/catalog",
        "/lineage",
        "/metrics",
        "/metrics/explore/total_revenue",
        "/metrics/values?dimension=a",
        "/ontology",
        "/agent-audit",
        "/pipelines",
        "/editor",
        "/dbt-docs",
        "/dbt-docs/index.html",
    ] {
        app.get(page).await.assert_redirect_to("/sign-in");
    }
    http.assert_sent_count(0);
}

#[laravel::test]
async fn the_sign_in_page_needs_no_session(app: Application) {
    app.get("/sign-in")
        .await
        .assert_ok()
        .assert_inertia()
        .component("SignIn")
        .equals("problem", serde_json::Value::Null)
        .missing("token");
    app.get("/sign-in")
        .with_session(signed_in())
        .await
        .assert_redirect_to("/overview");
}

#[laravel::test]
async fn a_wrong_token_is_refused(app: Application) {
    for wrong in [
        String::new(),
        "x".repeat(TOKEN.len()),
        format!("{TOKEN}x"),
        TOKEN[1..].to_owned(),
    ] {
        app.post("/sign-in")
            .from("/sign-in")
            .form([("token", wrong.as_str())])
            .await
            .assert_redirect_back()
            .assert_invalid(&["token"])
            .assert_session_missing("signed_in");
    }
}

#[laravel::test]
async fn the_right_token_signs_in_and_sign_out_ends_the_session(app: Application) {
    let signed = app.post("/sign-in").form([("token", TOKEN)]).await;
    signed
        .assert_redirect_to("/overview")
        .assert_session_has("signed_in", true);
    app.post("/sign-out")
        .with_session(signed_in())
        .await
        .assert_redirect_to("/sign-in")
        .assert_session_missing("signed_in");
}

#[laravel::test]
async fn the_pages_send_the_token_to_the_control_plane(app: Application) {
    let http = client::fake().with("127.0.0.1:8090/api/v1/overview", json!({}));
    app.get("/overview")
        .with_session(signed_in())
        .await
        .assert_ok();
    let bearer = format!("Bearer {TOKEN}");
    http.assert_sent(|request| request.has_header("authorization", &bearer));
}

#[laravel::test]
async fn a_foreign_host_is_refused(app: Application) {
    for host in ["evil.example", "localhost.evil.example:8000", "127.0.0.2"] {
        app.get("/sign-in")
            .header("host", host)
            .await
            .assert_status(400);
    }
    for host in ["localhost:8000", "127.0.0.1", "[::1]:8000"] {
        app.get("/sign-in").header("host", host).await.assert_ok();
    }
}
