//! `GET /api/v1/ontology`: the adapter's MCP exchange against a stand-in
//! engine (tests/fixtures/fake-open-ontologies.py), its problems, and, when
//! `MG_OPEN_ONTOLOGIES` names the pinned binary, the project's ontology read
//! by the real engine.

mod common;

use morrow_glow_control_plane::ontology::{check, ontology};
use morrow_glow_control_plane::store::{Run, Snapshot};
use serde_json::json;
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
    let answer = ontology(&sources(RETAIL, FAKE), &Snapshot::default());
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
    // Reasoning, quality checks and SHACL, with the fixed arguments the fake
    // engine insists on (a wrong argument would come back as a tool error).
    assert_eq!(answer["reasoning"]["profile"], "owl-rl");
    assert_eq!(answer["reasoning"]["inferred_count"], 1);
    assert_eq!(
        answer["inferred"],
        json!([{"subject": "https://e/r#Refund",
                "predicate": "http://www.w3.org/2000/01/rdf-schema#subClassOf",
                "object": "https://e/r#Thing"}])
    );
    assert_eq!(answer["validation"]["shapes"], "shapes.ttl");
    assert_eq!(answer["validation"]["conforms"], false);
    let findings = answer["findings"].as_array().expect("findings");
    let sources: Vec<_> = findings
        .iter()
        .map(|f| f["source"].as_str().unwrap_or(""))
        .collect();
    assert_eq!(sources, ["lint", "shacl"], "{findings:?}");
    assert_eq!(
        findings[0]["entity"], "https://e/r#Refund",
        "angle brackets dropped"
    );
    assert_eq!(findings[1]["severity"], "violation");
}

#[test]
fn without_the_options_the_ontology_is_not_configured() {
    let answer = ontology(&common::no_sources(), &Snapshot::default());
    assert_eq!(answer["classes"], serde_json::json!([]));
    assert!(
        answer["problems"][0]
            .as_str()
            .expect("problem")
            .contains("not configured")
    );
}

#[test]
fn an_engine_that_is_absent_or_cannot_start_is_a_problem() {
    for (engine, problem) in [
        ("/nonexistent/open-ontologies", "up --select"),
        ("/dev/null", "cannot be started"),
    ] {
        let answer = ontology(&sources(RETAIL, engine), &Snapshot::default());
        assert!(
            answer["problems"][0]
                .as_str()
                .expect("problem")
                .contains(problem),
            "{answer}"
        );
    }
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
    // Checked against the demo's successful dbt run.
    let scratch = common::Scratch::new("ontology-real");
    scratch.dbt_run("success", "dbt_build-bbbbbbb-0000002", 60);
    let mut with = scratch.sources();
    with.ontology = Some(PathBuf::from(RETAIL));
    with.open_ontologies = Some(PathBuf::from(&engine));
    let store = morrow_glow_control_plane::Store::new(with.clone());
    let answer = ontology(&with, &store.snapshot());
    assert_eq!(answer["problems"], serde_json::json!([]), "{answer}");
    let summary = &answer["catalog_check"];
    assert_eq!(
        summary["tables"],
        json!({"found": 7, "missing": 0, "unchecked": 0}),
        "{summary}"
    );
    assert_eq!(
        summary["columns"],
        json!({"found": 12, "missing": 0, "unchecked": 1}),
        "{summary}"
    );
    let placed_at = answer["properties"]
        .as_array()
        .and_then(|p| p.iter().find(|p| p["name"] == "placedAt"))
        .expect("placedAt");
    assert_eq!(
        placed_at["check"], "unchecked",
        "Order has no table of its own"
    );
    assert_eq!(answer["engine"]["name"], "open-ontologies");
    assert_eq!(answer["ontology"]["version"], "0.1.0-draft");
    assert_eq!(answer["classes"].as_array().map(Vec::len), Some(12));
    assert_eq!(answer["properties"].as_array().map(Vec::len), Some(15));
    let line = answer["classes"]
        .as_array()
        .and_then(|c| c.iter().find(|c| c["name"] == "OrderLine"))
        .expect("OrderLine");
    assert_eq!(line["table"], "gold.fct_order_items");
    // The real tools with the project's shapes: the draft ontology conforms
    // except where a class still lacks a description (Refund), which lint
    // reports too; OWL 2 RL reaches its fixpoint.
    assert_eq!(answer["reasoning"]["profile"], "owl-rl");
    assert_eq!(answer["reasoning"]["fixpoint_reached"], true);
    assert_eq!(
        answer["reasoning"]["inferred_count"].as_u64(),
        Some(answer["inferred"].as_array().map_or(0, Vec::len) as u64)
    );
    assert_eq!(answer["validation"]["shapes"], "shapes.ttl", "{answer}");
    let findings = answer["findings"].as_array().expect("findings");
    assert!(
        findings.iter().all(|f| f["severity"] != "error"),
        "no tool failed: {findings:?}"
    );
    assert!(
        findings.iter().any(|f| f["source"] == "shacl"
            && f["entity"].as_str().is_some_and(|e| e.ends_with("#Refund"))),
        "{findings:?}"
    );
}

/// The project vocabulary (docs/knowledge/project.ttl, S0) read by the pinned
/// engine with its shapes: it parses, and no SHACL rule is violated. Set
/// MG_OPEN_ONTOLOGIES to the binary's path to run this part.
#[test]
fn the_pinned_engine_validates_the_project_vocabulary() {
    let Ok(engine) = std::env::var("MG_OPEN_ONTOLOGIES") else {
        eprintln!("MG_OPEN_ONTOLOGIES not set: the real engine is not part of this run");
        return;
    };
    let project = concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../docs/knowledge/project.ttl"
    );
    let answer = ontology(&sources(project, &engine), &Snapshot::default());
    assert_eq!(answer["problems"], json!([]), "{answer}");
    assert_eq!(answer["ontology"]["version"], "0.1.0", "{answer}");
    assert_eq!(answer["validation"]["shapes"], "shapes.ttl", "{answer}");
    assert_eq!(answer["validation"]["conforms"], true, "{answer}");
    let findings = answer["findings"].as_array().expect("findings");
    assert!(
        findings
            .iter()
            .all(|f| f["source"] != "shacl" && f["severity"] != "error"),
        "{findings:?}"
    );
}

fn run(models: &[(&str, &str, Option<&[&str]>)]) -> Snapshot {
    let mut records: Vec<_> = models
        .iter()
        .map(|(schema, name, columns)| {
            let mut a = json!({"schema": schema, "name": name});
            if let Some(c) = columns {
                a["columns"] = json!(c);
            }
            json!({"record": "resource", "kind": "dbt-model", "key": name, "attributes": a})
        })
        .collect();
    records.push(json!({"record": "resource", "kind": "job-run", "key": "job-run:v1:test"}));
    Snapshot {
        dbt_runs: vec![Run {
            dir: "r".into(),
            records,
        }],
        ..Snapshot::default()
    }
}

fn answer() -> serde_json::Value {
    json!({
        "classes": [
            {"iri": "A", "parents": [], "table": "gold.a"},
            {"iri": "B", "parents": ["A"], "table": null},
            {"iri": "C", "parents": [], "table": "gold.gone"},
            {"iri": "D", "parents": [], "table": null},
            {"iri": "E", "parents": [], "table": "gold.e"}
        ],
        "properties": [
            {"name": "inherited", "domain": "B", "column": "x"},
            {"name": "typo", "domain": "A", "column": "y"},
            {"name": "on_gone", "domain": "C", "column": "x"},
            {"name": "no_domain", "domain": null, "column": "x"},
            {"name": "no_table", "domain": "D", "column": "x"},
            {"name": "undeclared", "domain": "E", "column": "x"},
            {"name": "relation_only", "domain": "A", "column": null}
        ]
    })
}

fn dbt_sources() -> morrow_glow_control_plane::Sources {
    common::Scratch::new("ontology-check").sources()
}

#[test]
fn mappings_are_checked_against_the_newest_dbt_run() {
    let mut value = answer();
    check(
        &mut value,
        &dbt_sources(),
        &run(&[("gold", "a", Some(&["x"])), ("gold", "e", None)]),
    );
    let status = |kind: &str, i: usize| value[kind][i]["check"].clone();
    assert_eq!(status("classes", 0), "found");
    assert_eq!(
        value["classes"][1].get("check"),
        None,
        "no table of its own"
    );
    assert_eq!(status("classes", 2), "missing");
    assert_eq!(status("classes", 4), "found");
    assert_eq!(
        status("properties", 0),
        "found",
        "column of the parent's table"
    );
    assert_eq!(value["properties"][0]["table"], "gold.a");
    assert_eq!(status("properties", 1), "missing");
    for i in 2..6 {
        assert_eq!(
            status("properties", i),
            "unchecked",
            "{}",
            value["properties"][i]
        );
        assert!(value["properties"][i]["check_reason"].is_string());
    }
    assert_eq!(
        value["properties"][6].get("check"),
        None,
        "no column to check"
    );
    assert_eq!(
        value["catalog_check"],
        json!({"run": "job-run:v1:test",
               "tables": {"found": 2, "missing": 1, "unchecked": 0},
               "columns": {"found": 1, "missing": 1, "unchecked": 4}})
    );
}

#[test]
fn without_a_dbt_run_nothing_is_checked() {
    let mut value = answer();
    check(
        &mut value,
        &common::no_sources(),
        &run(&[("gold", "a", Some(&["x"]))]),
    );
    assert_eq!(value["catalog_check"]["run"], json!(null));
    assert_eq!(value["catalog_check"]["tables"]["unchecked"], 3);
    assert_eq!(
        value["classes"][0]["check_reason"],
        "no dbt run to check against"
    );
}
