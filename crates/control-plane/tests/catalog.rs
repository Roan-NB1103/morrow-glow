//! The catalog from the dbt connector's records of real demo runs.

mod common;

use common::{Scratch, no_sources};
use morrow_glow_control_plane::Store;
use morrow_glow_control_plane::catalog::catalog;
use serde_json::{Value, json};

fn names(body: &Value, field: &str, of: &str) -> Vec<String> {
    let by_key = |key: &Value| {
        body["tables"]
            .as_array()
            .unwrap()
            .iter()
            .find(|t| t["key"] == *key)
            .unwrap()["name"]
            .as_str()
            .unwrap()
            .to_owned()
    };
    let table = body["tables"]
        .as_array()
        .unwrap()
        .iter()
        .find(|t| t["name"] == of)
        .unwrap();
    table[field]
        .as_array()
        .unwrap()
        .iter()
        .map(by_key)
        .collect()
}

#[test]
fn catalog_of_the_demo_run() {
    let scratch = Scratch::new("catalog-demo");
    scratch.dbt_run("failure", "dbt_build-aaaaaaa-0000001", 600);
    scratch.dbt_run("success", "dbt_build-bbbbbbb-0000002", 60);
    let store = Store::new(scratch.sources());
    let body = catalog(store.sources(), &store.snapshot());

    let layers: Vec<(&str, &str)> = body["tables"]
        .as_array()
        .unwrap()
        .iter()
        .map(|t| (t["layer"].as_str().unwrap(), t["kind"].as_str().unwrap()))
        .collect();
    // 7 Bronze sources first, then 8 Silver and 6 Gold models, as the overview counts them.
    assert_eq!(
        layers
            .iter()
            .filter(|l| **l == ("bronze", "source"))
            .count(),
        7
    );
    assert_eq!(
        layers.iter().filter(|l| **l == ("silver", "model")).count(),
        8
    );
    assert_eq!(
        layers.iter().filter(|l| **l == ("gold", "model")).count(),
        6
    );
    assert_eq!(layers.len(), 21);
    assert!(
        layers
            .windows(2)
            .all(|w| w[0].0 <= w[1].0 || w[0].0 == "silver"),
        "bronze, silver, gold order: {layers:?}"
    );
    assert_eq!(body["truncated"], false);
    assert_eq!(
        body["edges"].as_array().unwrap().len(),
        22,
        "one edge per dbt depends_on"
    );
    // As the fixture's manifest.json parent_map and child_map say.
    assert_eq!(names(&body, "upstream", "customers"), ["raw_customers"]);
    assert_eq!(
        names(&body, "downstream", "raw_customers"),
        ["customer_versions", "customers"]
    );
    assert_eq!(
        names(&body, "upstream", "dim_customer_scd2"),
        ["customer_versions"]
    );
    assert!(
        body["run"]["key"].as_str().unwrap().starts_with("job-run:"),
        "{}",
        body["run"]
    );
}

#[test]
fn without_a_dbt_source_the_catalog_is_empty() {
    let body = catalog(&no_sources(), &Default::default());
    assert_eq!(
        body,
        json!({"run": null, "tables": [], "edges": [], "truncated": false})
    );
}
