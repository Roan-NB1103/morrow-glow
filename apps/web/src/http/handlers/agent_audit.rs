//! The Agent audit page. Sample data only: the read-only MCP gateway and
//! its audit log come in a later iteration (roadmap "Re-plan 2026-12-22"),
//! so the page shows a fixed, labelled sample and asks nothing of the
//! Control Plane.

use laravel::inertia::{self, Page, props};

pub async fn show() -> Page {
    inertia::render("AgentAudit", props! { sample => true })
}
