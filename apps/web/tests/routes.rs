//! Routes outside the pages: the start page, the health check and unknown paths.

use laravel::testing::prelude::*;

#[laravel::test]
async fn the_start_page_redirects_to_the_overview(app: Application) {
    app.get("/").await.assert_redirect_to("/overview");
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
