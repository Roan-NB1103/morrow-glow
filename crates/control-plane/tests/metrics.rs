//! `GET /api/v1/metrics` on the recorded golden result of the demo data.

mod common;

use morrow_glow_control_plane::metrics::{DEFINITIONS, metrics};
use std::path::PathBuf;

const GOLDEN: &str = concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/../../demo/dbt/golden/demo.json"
);

#[test]
fn the_golden_result_is_served_per_day_and_in_total() {
    let mut sources = common::no_sources();
    sources.metrics = Some(PathBuf::from(GOLDEN));
    let answer = metrics(&sources);
    assert_eq!(answer["problems"], serde_json::json!([]));
    assert_eq!(answer["source"]["kind"], "golden-result");
    assert_eq!(answer["source"]["through_batch"], "2026-01-04");
    let daily = answer["daily"].as_array().expect("daily");
    assert_eq!(daily.len(), 30);
    assert!(daily.iter().all(|row| row["grain"] == "day"));
    let totals = answer["totals"].as_array().expect("totals");
    assert_eq!(totals.len(), 1);
    assert_eq!(totals[0]["total_revenue"], "842428.28");
    assert_eq!(totals[0]["order_count"], 5570);
    assert_eq!(answer["truncated"], false);
    let names: Vec<&str> = answer["definitions"]
        .as_array()
        .expect("definitions")
        .iter()
        .map(|d| d["name"].as_str().expect("name"))
        .collect();
    assert_eq!(names, DEFINITIONS.map(|d| d.0));
    assert!(answer["definitions"][0]["status"] == "proposed");
}

#[test]
fn without_a_file_only_the_definitions_are_served() {
    let answer = metrics(&common::no_sources());
    assert_eq!(answer["source"], serde_json::Value::Null);
    assert_eq!(answer["daily"], serde_json::json!([]));
    assert_eq!(answer["definitions"].as_array().map(Vec::len), Some(5));
}

#[test]
fn an_unreadable_file_is_a_problem_not_an_error() {
    let mut sources = common::no_sources();
    sources.metrics = Some(PathBuf::from("/nonexistent/metrics.json"));
    let answer = metrics(&sources);
    assert_eq!(answer["problems"].as_array().map(Vec::len), Some(1));
    assert_eq!(answer["source"], serde_json::Value::Null);
}
