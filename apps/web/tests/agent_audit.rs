//! The Agent audit page: sample data only, no request to the Control Plane.

use laravel::http::client;
use laravel::testing::prelude::*;

#[laravel::test]
async fn the_agent_audit_is_a_labelled_sample(app: Application) {
    let http = client::fake();
    app.get("/agent-audit")
        .with_session(json!({ "signed_in": true }))
        .await
        .assert_ok()
        .assert_inertia()
        .component("AgentAudit")
        .equals("sample", true);
    http.assert_sent_count(0);
}
