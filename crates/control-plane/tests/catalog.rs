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

/// A model saved in the SQL editor (ADR-0024) has another name in dbt than its
/// table: `gold__orders` with the alias `orders`, next to the project's
/// `silver.orders`. The catalog shows both as their tables, with their lineage.
#[test]
fn a_saved_model_is_shown_as_its_table() {
    const SAVED: &str = "model.mg_retail.gold__orders";
    const ORDERS: &str = "model.mg_retail.orders";
    let scratch = Scratch::new("catalog-saved");
    let run = scratch.dbt_run("success", "dbt_build-aaaaaaa-0000001", 60);
    let path = run.join("manifest.json");
    let mut manifest: Value = serde_json::from_slice(&std::fs::read(&path).unwrap()).unwrap();
    let mut node = manifest["nodes"][ORDERS].clone();
    node["unique_id"] = json!(SAVED);
    node["name"] = json!("gold__orders");
    node["alias"] = json!("orders");
    node["schema"] = json!("gold");
    node["relation_name"] = json!("\"lake\".\"gold\".\"orders\"");
    node["depends_on"]["nodes"] = json!([ORDERS]);
    manifest["nodes"][SAVED] = node;
    std::fs::write(&path, manifest.to_string()).unwrap();
    let store = Store::new(scratch.sources());
    let body = catalog(store.sources(), &store.snapshot());

    let tables = body["tables"].as_array().unwrap();
    assert_eq!(tables.len(), 22); // the demo's 21 and the saved one
    let mut layers: Vec<&Value> = tables
        .iter()
        .filter(|t| t["name"] == "orders")
        .map(|t| &t["layer"])
        .collect();
    layers.sort_by_key(|l| l.as_str());
    assert_eq!(layers, ["gold", "silver"]);
    let key = |layer: &str| {
        &tables
            .iter()
            .find(|t| t["name"] == "orders" && t["layer"] == layer)
            .unwrap()["key"]
    };
    let edges = body["edges"].as_array().unwrap();
    assert!(edges.contains(&json!({"from": key("silver"), "to": key("gold")})));
}
