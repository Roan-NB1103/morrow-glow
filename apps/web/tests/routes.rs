//! Routes outside the pages: the health check and unknown paths.

use laravel::testing::prelude::*;

#[laravel::test]
async fn the_health_check_answers(app: Application) {
    app.get("/up").await.assert_ok();
}

#[laravel::test]
async fn an_unknown_path_is_not_found(app: Application) {
    app.get("/no-such-page").await.assert_not_found();
}
