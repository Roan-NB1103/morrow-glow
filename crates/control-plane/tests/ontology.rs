//! `GET /api/v1/ontology`: the adapter's MCP exchange against a stand-in
//! engine (tests/fixtures/fake-open-ontologies.py), its problems, and, when
//! `MG_OPEN_ONTOLOGIES` names the pinned binary, the project's ontology read
//! by the real engine.

mod common;

use morrow_glow_control_plane::ontology::ontology;
use std::path::PathBuf;

const FAKE: &str = concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/tests/fixtures/fake-open-ontologies.py"
);
const RETAIL: &str = concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/../../demo/ontology/retail.ttl"
);

fn sources(file: &str, engine: &str) -> morrow_glow_control_plane::Sources {
    let mut sources = common::no_sources();
    sources.ontology = Some(PathBuf::from(file));
    sources.open_ontologies = Some(PathBuf::from(engine));
    sources
}

#[test]
fn classes_and_properties_come_from_the_engine() {
    let answer = ontology(&sources(RETAIL, FAKE));
    assert_eq!(answer["problems"], serde_json::json!([]), "{answer}");
    assert_eq!(answer["engine"]["name"], "fake-open-ontologies");
    assert_eq!(answer["ontology"]["label"], "Fake");
    assert_eq!(answer["ontology"]["triples"], 7);
    assert_eq!(answer["ontology"]["file"], "retail.ttl");
    let classes = answer["classes"].as_array().expect("classes");
    assert_eq!(classes.len(), 3, "one entry per class, parents merged");
    let line = &classes[1];
    assert_eq!(line["name"], "OrderLine");
    assert_eq!(line["label"], "Order line");
    assert_eq!(line["table"], "gold.fct_order_items");
    assert_eq!(classes[0]["comment"], "An order", "language tag dropped");
    assert_eq!(classes[2]["parents"].as_array().map(Vec::len), Some(2));
    let props = answer["properties"].as_array().expect("properties");
    assert_eq!(props[0]["kind"], "relation");
    assert_eq!(props[1]["kind"], "attribute");
    assert_eq!(props[1]["column"], "line_amount");
}

#[test]
fn without_the_options_the_ontology_is_not_configured() {
    let answer = ontology(&common::no_sources());
    assert_eq!(answer["classes"], serde_json::json!([]));
    assert!(
        answer["problems"][0]
            .as_str()
            .expect("problem")
            .contains("not configured")
    );
}

#[test]
fn an_engine_that_cannot_start_is_a_problem() {
    let answer = ontology(&sources(RETAIL, "/nonexistent/open-ontologies"));
    assert!(
        answer["problems"][0]
            .as_str()
            .expect("problem")
            .contains("cannot be started")
    );
}

#[test]
fn the_options_go_together() {
    let args = ["--ontology", RETAIL].map(str::to_owned);
    assert!(morrow_glow_control_plane::parse(args).is_err());
}

/// The real engine, built by tools/frame/open-ontologies.sh; set
/// MG_OPEN_ONTOLOGIES to its path to run this part.
#[test]
fn the_pinned_engine_reads_the_project_ontology() {
    let Ok(engine) = std::env::var("MG_OPEN_ONTOLOGIES") else {
        eprintln!("MG_OPEN_ONTOLOGIES not set: the real engine is not part of this run");
        return;
    };
    let answer = ontology(&sources(RETAIL, &engine));
    assert_eq!(answer["problems"], serde_json::json!([]), "{answer}");
    assert_eq!(answer["engine"]["name"], "open-ontologies");
    assert_eq!(answer["ontology"]["version"], "0.1.0-draft");
    assert_eq!(answer["classes"].as_array().map(Vec::len), Some(12));
    assert_eq!(answer["properties"].as_array().map(Vec::len), Some(15));
    let line = answer["classes"]
        .as_array()
        .and_then(|c| c.iter().find(|c| c["name"] == "OrderLine"))
        .expect("OrderLine");
    assert_eq!(line["table"], "gold.fct_order_items");
}
