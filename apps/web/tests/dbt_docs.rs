//! The dbt docs site: passed on from the Control Plane, with headers that
//! keep the page to this origin.

use laravel::http::client;
use laravel::testing::prelude::*;

fn signed_in() -> serde_json::Value {
    json!({ "signed_in": true })
}

#[laravel::test]
async fn a_file_passes_with_its_type_and_strict_headers(app: Application) {
    let http = client::fake().with(
        "*/api/v1/dbt-docs*",
        client::response()
            .body("<html>docs</html>")
            .header("content-type", "text/html; charset=utf-8"),
    );
    let page = app
        .get("/dbt-docs/index.html")
        .with_session(signed_in())
        .await;
    page.assert_ok()
        .assert_see("docs")
        .assert_header("content-type", "text/html; charset=utf-8")
        .assert_header("cache-control", "no-store")
        .assert_header("x-content-type-options", "nosniff");
    let policy = page.header("content-security-policy").expect("a policy");
    assert!(policy.contains("default-src 'none'"));
    assert!(policy.contains("connect-src 'self'"));
    assert!(!policy.contains("http"), "no other origin: {policy}");
    http.assert_sent(|sent| sent.url().ends_with("/api/v1/dbt-docs?file=index.html"));
}

#[laravel::test]
async fn a_path_cannot_add_parameters(app: Application) {
    let http = client::fake().with("*/api/v1/dbt-docs*", client::response().status(400));
    app.get("/dbt-docs/a%26file=b")
        .with_session(signed_in())
        .await
        .assert_not_found();
    http.assert_sent(|sent| sent.url().ends_with("?file=a%26file%3Db"));
}

#[laravel::test]
async fn before_the_first_generation_the_page_says_so(app: Application) {
    let _http = client::fake().with("*/api/v1/dbt-docs*", client::response().status(404));
    app.get("/dbt-docs/index.html")
        .with_session(signed_in())
        .await
        .assert_not_found()
        .assert_see("not ready yet");
}

#[laravel::test]
async fn the_module_without_a_hash_in_its_name_is_checked_each_time(app: Application) {
    app.get("/build/dbt-docs.js?/+esm")
        .await
        .assert_header("cache-control", "no-cache");
}

#[laravel::test]
async fn a_wrong_token_is_not_a_missing_file(app: Application) {
    let _http = client::fake().with("*/api/v1/dbt-docs*", client::response().status(401));
    let page = app
        .get("/dbt-docs/index.html")
        .with_session(signed_in())
        .await;
    assert_eq!(page.status(), 502);
}
