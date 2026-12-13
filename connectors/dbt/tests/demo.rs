//! ADR-0014 validation items 1–3 and 6 on the artifacts of two real demo
//! runs (tests/fixtures/demo-2026-12-13, synthetic data). Expectations are
//! computed from the fixture files and from the asset graph that Dagster
//! served, not from the extractor's code.

use morrow_glow_connector_dbt::{CatalogMap, DbtArtifacts};
use morrow_glow_connector_sdk::{ArtifactSource, Timestamp};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};

const READ_AT: &str = "2026-12-13T13:00:00Z";
const PROJECT: &str = "dbt-model:v1:playground/mg_retail/";

fn fixtures() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/demo-2026-12-13")
}

fn demo_catalogs() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../../demo/dbt/catalogs.yml")
}

fn extract_bytes(run: &str) -> Vec<u8> {
    let catalogs = CatalogMap::read(&demo_catalogs()).unwrap();
    let source = DbtArtifacts::new(&fixtures().join(run), catalogs, "playground").unwrap();
    source
        .extract(Timestamp::parse(READ_AT).unwrap())
        .unwrap()
        .to_json_lines()
}

fn extract(run: &str) -> Vec<Value> {
    String::from_utf8(extract_bytes(run))
        .unwrap()
        .lines()
        .map(|l| serde_json::from_str(l).unwrap())
        .collect()
}

fn read_json(path: &Path) -> Value {
    serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
}

/// `model.mg_retail.orders` → the key the extractor should give it.
fn key(unique_id: &str) -> String {
    let encoded: String = unique_id
        .bytes()
        .map(|b| {
            if b.is_ascii_alphanumeric() || b == b'_' || b == b'-' {
                char::from(b).to_string()
            } else {
                format!("%{b:02X}")
            }
        })
        .collect();
    format!("{PROJECT}{encoded}")
}

fn of_type<'a>(records: &'a [Value], record: &str, kind: &str) -> Vec<&'a Value> {
    let field = if record == "resource" { "kind" } else { "type" };
    records
        .iter()
        .filter(|r| r["record"] == record && r[field] == kind)
        .collect()
}

/// Validation item 1: exactly the manifest's models and sources, every
/// `depends_on` edge, and the same edges as Dagster's asset graph.
#[test]
fn graph_equals_the_manifest_and_dagster() {
    let records = extract("success");
    let manifest = read_json(&fixtures().join("success/manifest.json"));

    let mut expected: BTreeSet<String> = BTreeSet::new();
    let mut expected_edges: BTreeSet<(String, String)> = BTreeSet::new();
    for (id, node) in manifest["nodes"].as_object().unwrap() {
        if node["resource_type"] == "model" {
            expected.insert(key(id));
            for dep in node["depends_on"]["nodes"].as_array().unwrap() {
                expected_edges.insert((key(id), key(dep.as_str().unwrap())));
            }
        }
    }
    for id in manifest["sources"].as_object().unwrap().keys() {
        expected.insert(key(id));
    }
    assert_eq!(expected.len(), 21, "14 models and 7 sources in the fixture");

    let models = of_type(&records, "resource", "dbt-model");
    let got: BTreeSet<String> = models
        .iter()
        .map(|r| r["key"].as_str().unwrap().to_owned())
        .collect();
    assert_eq!(got, expected);
    assert_eq!(models.len(), 21, "no key twice");
    let by_type = |t: &str| {
        models
            .iter()
            .filter(|r| r["attributes"]["resource_type"] == t)
            .count()
    };
    assert_eq!((by_type("model"), by_type("source")), (14, 7));

    let edges: BTreeSet<(String, String)> = of_type(&records, "relation", "depends_on")
        .iter()
        .map(|r| {
            (
                r["from"].as_str().unwrap().to_owned(),
                r["to"]["key"].as_str().unwrap().to_owned(),
            )
        })
        .collect();
    assert_eq!(edges, expected_edges);
    assert_eq!(
        of_type(&records, "relation", "depends_on").len(),
        expected_edges.len()
    );

    // Dagster names a model `<schema>/<name>` and a source `<source name>/<name>`.
    let dagster_name: BTreeMap<String, String> = models
        .iter()
        .map(|r| {
            let a = &r["attributes"];
            let group = if a["resource_type"] == "source" {
                &a["source_name"]
            } else {
                &a["schema"]
            };
            (
                r["key"].as_str().unwrap().to_owned(),
                format!(
                    "{}/{}",
                    group.as_str().unwrap(),
                    a["name"].as_str().unwrap()
                ),
            )
        })
        .collect();
    let graph = read_json(&fixtures().join("dagster-graph.json"));
    let graph = graph.as_object().unwrap();
    let names: BTreeSet<&String> = dagster_name.values().collect();
    assert_eq!(
        names,
        graph.keys().collect::<BTreeSet<_>>(),
        "the same 21 assets"
    );
    let dagster_edges: BTreeSet<(String, String)> = graph
        .iter()
        .flat_map(|(name, asset)| {
            asset["deps"]
                .as_array()
                .unwrap()
                .iter()
                .map(move |d| (name.clone(), d.as_str().unwrap().to_owned()))
        })
        .collect();
    let our_edges: BTreeSet<(String, String)> = edges
        .iter()
        .map(|(a, b)| (dagster_name[a].clone(), dagster_name[b].clone()))
        .collect();
    assert_eq!(our_edges, dagster_edges);
    assert!(our_edges.len() >= 20, "{} edges", our_edges.len());
}

/// Validation item 2, successful run: one job run, 14 model results, 116
/// tests and 3 unit tests, all passing, each on the node it tests.
#[test]
fn the_successful_run() {
    let records = extract("success");
    let runs = of_type(&records, "resource", "job-run");
    assert_eq!(runs.len(), 1);
    let run = runs[0];
    assert_eq!(
        run["key"],
        "job-run:v1:playground/dbt/01a26f6d-e3e2-729b-80f9-08a1f664d0de"
    );
    let a = &run["attributes"];
    assert_eq!(a["outcome"], "success");
    assert_eq!(a["command"], "build");
    assert_eq!(a["project"], "mg_retail");
    assert_eq!(
        a["results"],
        serde_json::json!({"model": {"success": 14}, "test": {"pass": 116}, "unit_test": {"pass": 3}})
    );
    assert!(a.get("unattached_tests").is_none());

    let rels = of_type(&records, "relation", "runs");
    assert_eq!(rels.len(), 14, "one per model");
    let manifest = read_json(&fixtures().join("success/manifest.json"));
    let mut tests = 0;
    let mut unit_tests = 0;
    for r in &rels {
        assert_eq!(r["from"], run["key"]);
        assert_eq!(r["attributes"]["status"], "success");
        assert!(
            r["attributes"]["started_at"].as_str().unwrap()
                <= r["attributes"]["completed_at"].as_str().unwrap()
        );
        for t in r["attributes"]["tests"].as_array().unwrap() {
            assert_eq!(t["status"], "pass");
            let id = t["unique_id"].as_str().unwrap();
            // The test is attached to the node this relation points to.
            let target = if let Some(test) = manifest["nodes"].get(id) {
                tests += 1;
                assert_eq!(t["failures"], 0);
                test["attached_node"]
                    .as_str()
                    .or_else(|| test["depends_on"]["nodes"][0].as_str())
                    .unwrap()
                    .to_owned()
            } else {
                unit_tests += 1;
                manifest["unit_tests"][id]["tested_node_unique_id"]
                    .as_str()
                    .unwrap()
                    .to_owned()
            };
            assert_eq!(r["to"]["key"], key(&target), "{id}");
        }
    }
    assert_eq!((tests, unit_tests), (116, 3));
}

/// Validation item 2, failed run: Silver succeeded, Gold failed.
#[test]
fn the_failed_run() {
    let records = extract("failure");
    let run = of_type(&records, "resource", "job-run")[0];
    assert_eq!(run["attributes"]["outcome"], "error");
    assert_eq!(
        run["attributes"]["results"],
        serde_json::json!({
            "model": {"success": 8, "error": 5, "skipped": 1},
            "test": {"pass": 63, "skipped": 53},
            "unit_test": {"pass": 1, "skipped": 2}
        })
    );
    let mut status: BTreeMap<String, (String, Vec<String>)> = BTreeMap::new();
    for r in of_type(&records, "relation", "runs") {
        let name = r["to"]["key"]
            .as_str()
            .unwrap()
            .rsplit("%2E")
            .next()
            .unwrap()
            .to_owned();
        let tests = r["attributes"]["tests"]
            .as_array()
            .unwrap()
            .iter()
            .map(|t| t["status"].as_str().unwrap().to_owned())
            .collect();
        status.insert(
            name,
            (
                r["attributes"]["status"].as_str().unwrap().to_owned(),
                tests,
            ),
        );
    }
    let gold_error = [
        "dim_customer_scd2",
        "dim_date",
        "dim_product",
        "dim_store",
        "fct_payments",
    ];
    let models = read_json(&fixtures().join("failure/manifest.json"));
    let mut gold_tests = 0;
    for (id, node) in models["nodes"].as_object().unwrap() {
        if node["resource_type"] != "model" {
            continue;
        }
        let name = node["name"].as_str().unwrap();
        let (got, tests) = &status[name];
        let layer = node["schema"].as_str().unwrap();
        let want = match (layer, name) {
            ("silver", _) => "success",
            ("gold", "fct_order_items") => "skipped",
            ("gold", n) if gold_error.contains(&n) => "error",
            _ => panic!("unexpected model {id}"),
        };
        assert_eq!(got, want, "{name}");
        if layer == "gold" {
            gold_tests += tests.len();
        }
        if want != "success" {
            assert!(
                tests.iter().all(|t| t == "skipped" || t == "pass"),
                "{name}: {tests:?}"
            );
        } else {
            assert!(tests.iter().all(|t| t == "pass"), "{name}: {tests:?}");
        }
    }
    assert_eq!(
        gold_tests,
        53 + 3,
        "53 tests and the 3 unit tests of Gold models"
    );
}

/// Validation item 3: tables by locator, `lake` mapped to `playground`,
/// all unresolved.
#[test]
fn tables_by_locator() {
    let records = extract("success");
    let mut tables = BTreeMap::new();
    for kind in ["materializes", "refers_to"] {
        for r in of_type(&records, "relation", kind) {
            assert_eq!(r["to"]["resolution"], "unresolved");
            assert_eq!(r["to"]["table"]["catalog"], "playground");
            assert_eq!(r["attributes"]["dbt_database"], "lake");
            let t = &r["to"]["table"];
            let name = format!(
                "{}.{}",
                t["namespace"][0].as_str().unwrap(),
                t["name"].as_str().unwrap()
            );
            assert!(tables.insert(name, kind).is_none(), "one table per node");
            let artifacts: Vec<&str> = r["provenance"]
                .as_array()
                .unwrap()
                .iter()
                .map(|p| p["artifact"].as_str().unwrap())
                .collect();
            assert_eq!(artifacts, ["catalogs.yml", "manifest.json"]);
        }
    }
    let count = |k: &str| tables.values().filter(|v| **v == k).count();
    assert_eq!((count("materializes"), count("refers_to")), (14, 7));
    assert_eq!(tables.get("silver.orders"), Some(&"materializes"));
    assert_eq!(tables.get("gold.fct_order_items"), Some(&"materializes"));
    assert_eq!(tables.get("bronze.raw_orders"), Some(&"refers_to"));
}

/// Provenance on every record; no host path and no dbt message text.
#[test]
fn provenance_and_privacy() {
    let text = String::from_utf8(extract_bytes("failure")).unwrap();
    for line in text.lines() {
        let r: Value = serde_json::from_str(line).unwrap();
        let prov = r["provenance"].as_array().unwrap();
        assert!(!prov.is_empty(), "{line}");
        for p in prov {
            assert_eq!(p["read_at"], READ_AT);
            assert_eq!(p["sha256"].as_str().unwrap().len(), 64);
        }
    }
    let manifest_sha = morrow_glow_connector_sdk::sha256::hex_digest(
        &std::fs::read(fixtures().join("failure/manifest.json")).unwrap(),
    );
    assert!(text.contains(&format!(
        r#"{{"artifact":"manifest.json","sha256":"{manifest_sha}","schema_version":"https://schemas.getdbt.com/dbt/manifest/v12.json","tool":"dbt","tool_version":"2.0.15","read_at":"{READ_AT}"}}"#
    )));
    for needle in [
        "Forbidden",
        "mg_writer",
        "Database Error",
        "/tmp/",
        env!("CARGO_MANIFEST_DIR"),
    ] {
        assert!(!text.contains(needle), "{needle}");
    }
}

/// Validation item 6 (part): the same inputs give the same bytes, and the
/// output equals the recorded output.
#[test]
fn same_bytes_and_recorded_output() {
    for run in ["success", "failure"] {
        let first = extract_bytes(run);
        assert_eq!(first, extract_bytes(run), "{run}");
        let expected = fixtures().join(format!("{run}.expected.jsonl"));
        if std::env::var_os("MG_WRITE_EXPECTED").is_some() {
            std::fs::write(&expected, &first).unwrap();
        }
        let recorded = std::fs::read(&expected).unwrap_or_default();
        assert!(
            recorded == first,
            "{run}: output differs from {}; review the difference, then write it with MG_WRITE_EXPECTED=1",
            expected.display()
        );
    }
}
