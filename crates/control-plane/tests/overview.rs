//! The overview from the extractors' records of real demo runs.

mod common;

use common::{Scratch, no_sources};
use morrow_glow_control_plane::Store;
use morrow_glow_control_plane::overview::overview;
use serde_json::{Value, json};

#[test]
fn overview_of_the_demo_runs() {
    let scratch = Scratch::new("overview-demo");
    scratch.dbt_run("failure", "dbt_build-aaaaaaa-0000001", 600);
    scratch.dbt_run("success", "dbt_build-bbbbbbb-0000002", 60);
    scratch.dlt_runs();
    let store = Store::new(scratch.sources());
    let body = overview(store.sources(), &store.snapshot());

    assert_eq!(body["problems"], json!([]), "{body:#}");
    assert_eq!(body["dbt"]["runs"], 2);
    let last = &body["dbt"]["last_run"]["attributes"];
    assert_eq!(
        (last["outcome"].as_str(), last["command"].as_str()),
        (Some("success"), Some("build"))
    );
    assert_eq!(last["results"]["test"]["pass"], 116);
    assert_eq!(body["dlt"]["loads"], 2);
    assert_eq!(body["dlt"]["pipelines"], json!(["synthetic_retail_bronze"]));
    assert_eq!(
        body["dlt"]["last_load"]["attributes"]["load_id"],
        "1797383743.51439"
    );
    // Bronze: the tables dlt writes, the same 7 as dbt's sources; Silver, Gold: dbt models.
    let layers = json!([{"name": "bronze", "tables": 7}, {"name": "silver", "tables": 8}, {"name": "gold", "tables": 6}]);
    assert_eq!(body["layers"], layers);
}

#[test]
fn a_broken_run_is_listed_and_the_rest_still_shown() {
    let scratch = Scratch::new("overview-broken");
    scratch.dbt_run("success", "dbt_build-ccccccc-0000003", 120);
    let broken = scratch.0.join("dbt-runs/dbt_build-ddddddd-0000004");
    std::fs::create_dir(&broken).expect("dir");
    std::fs::write(broken.join("manifest.json"), "{").expect("write");
    let store = Store::new(scratch.sources());
    let body = overview(store.sources(), &store.snapshot());
    assert_eq!(body["dbt"]["runs"], 1);
    assert_eq!(body["problems"][0]["dir"], "dbt_build-ddddddd-0000004");
    assert_eq!(
        (
            body["dlt"]["loads"].as_u64(),
            body["dlt"]["last_load"].is_null()
        ),
        (Some(0), true)
    );
}

#[test]
fn sources_that_are_not_configured_are_null() {
    let store = Store::new(no_sources());
    let body = overview(store.sources(), &store.snapshot());
    assert_eq!((body["dbt"].is_null(), body["dlt"].is_null()), (true, true));
    let tables: Vec<&Value> = body["layers"]
        .as_array()
        .expect("layers")
        .iter()
        .map(|l| &l["tables"])
        .collect();
    assert_eq!(tables, [&json!(0), &json!(0), &json!(0)]);
}
