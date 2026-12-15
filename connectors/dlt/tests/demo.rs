//! ADR-0014 validation items 3 and 6 for dlt on the run reports of two real
//! demo loads (tests/fixtures/demo-2026-12-13, synthetic data). Expectations
//! are computed from the fixture files, not from the extractor's code.

use morrow_glow_connector_dlt::DltRun;
use morrow_glow_connector_sdk::{ArtifactSource, Timestamp};
use serde_json::{Value, json};
use std::collections::BTreeSet;
use std::path::{Path, PathBuf};

const READ_AT: &str = "2026-12-13T21:00:00Z";
const PIPELINE: &str = "synthetic_retail_bronze";
const PIPELINE_KEY: &str = "dlt-pipeline:v1:playground/synthetic_retail_bronze";
const LOADS: [&str; 2] = ["1797192890.6910584", "1797192900.3622572"];

fn fixtures() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/demo-2026-12-13")
}

fn run_dir(load_id: &str) -> PathBuf {
    fixtures().join("runs").join(PIPELINE).join(load_id)
}

fn extract_bytes(load_id: &str) -> Vec<u8> {
    DltRun::new(&run_dir(load_id), "playground")
        .unwrap()
        .extract(Timestamp::parse(READ_AT).unwrap())
        .unwrap()
        .to_json_lines()
}

fn extract(load_id: &str) -> Vec<Value> {
    String::from_utf8(extract_bytes(load_id))
        .unwrap()
        .lines()
        .map(|l| serde_json::from_str(l).unwrap())
        .collect()
}

fn read_json(path: &Path) -> Value {
    serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
}

fn run_key(load_id: &str) -> String {
    format!(
        "job-run:v1:playground/dlt/{PIPELINE}/{}",
        load_id.replace('.', "%2E")
    )
}

fn of_type<'a>(records: &'a [Value], record: &str, kind: &str) -> Vec<&'a Value> {
    let field = if record == "resource" { "kind" } else { "type" };
    records
        .iter()
        .filter(|r| r["record"] == record && r[field] == kind)
        .collect()
}

/// The tables of dlt's schema that hold loaded data: not dlt's own (`_dlt*`),
/// with a typed column, and seen by the normalizer.
fn data_tables(schema: &Value) -> BTreeSet<String> {
    schema["tables"]
        .as_object()
        .unwrap()
        .iter()
        .filter(|(name, t)| {
            !name.starts_with("_dlt")
                && t["x-normalizer"]["seen-data"] == true
                && t["columns"]
                    .as_object()
                    .unwrap()
                    .values()
                    .any(|c| c.get("data_type").is_some())
        })
        .map(|(name, _)| name.clone())
        .collect()
}

/// Each load: the pipeline, a `writes` relation per data table of dlt's
/// schema with its columns, the job run and its `runs` relation with what
/// this load wrote.
#[test]
fn each_load_gives_its_pipeline_tables_and_run() {
    for load_id in LOADS {
        let records = extract(load_id);
        let report = read_json(&run_dir(load_id).join("load.json"));
        let schema = read_json(&run_dir(load_id).join("synthetic_retail.schema.json"));
        let tables = data_tables(&schema);
        for t in report["tables"].as_array().unwrap() {
            assert!(tables.contains(t["name"].as_str().unwrap()), "{t}");
        }
        assert_eq!(
            records.len(),
            tables.len() + 3,
            "{load_id}: 2 resources, a writes relation per data table and runs"
        );

        let pipelines = of_type(&records, "resource", "dlt-pipeline");
        assert_eq!(pipelines.len(), 1);
        assert_eq!(pipelines[0]["key"], PIPELINE_KEY);
        assert_eq!(pipelines[0]["attributes"]["pipeline"], PIPELINE);
        assert_eq!(
            pipelines[0]["attributes"]["destination"],
            report["destination"]
        );
        assert_eq!(
            pipelines[0]["attributes"]["schema_name"],
            "synthetic_retail"
        );

        let writes = of_type(&records, "relation", "writes");
        assert_eq!(writes.len(), tables.len());
        for name in &tables {
            let name = name.as_str();
            let w: Vec<_> = writes
                .iter()
                .filter(|w| w["to"]["table"]["name"] == name)
                .collect();
            assert_eq!(w.len(), 1, "{load_id}: {name}");
            let w = w[0];
            assert_eq!(w["from"], PIPELINE_KEY);
            assert_eq!(
                w["to"],
                json!({
                    "table": {"catalog": "playground", "namespace": ["bronze"], "name": name},
                    "resolution": "unresolved",
                })
            );
            let dlt_table = &schema["tables"][name];
            let mut expected: Vec<Value> = dlt_table["columns"]
                .as_object()
                .unwrap()
                .iter()
                .map(|(column, c)| {
                    json!({"name": column, "data_type": c["data_type"], "nullable": c["nullable"]})
                })
                .collect();
            expected.sort_by(|a, b| a["name"].as_str().cmp(&b["name"].as_str()));
            assert_eq!(w["attributes"]["columns"], Value::Array(expected), "{name}");
            for column in ["_dlt_id", "_dlt_load_id", "_mg_source_file", "updated_at"] {
                assert!(
                    dlt_table["columns"].get(column).is_some(),
                    "{name}: {column}"
                );
            }
            assert_eq!(w["attributes"]["write_disposition"], "append");
            assert_eq!(w["attributes"]["table_format"], "iceberg");
            assert_eq!(w["attributes"]["resource"], name);
        }

        let runs = of_type(&records, "resource", "job-run");
        assert_eq!(runs.len(), 1);
        let run = runs[0];
        assert_eq!(run["key"], run_key(load_id));
        let a = &run["attributes"];
        assert_eq!(a["system"], "dlt");
        assert_eq!(a["pipeline"], PIPELINE);
        assert_eq!(a["load_id"], load_id);
        assert_eq!(a["outcome"], "success");
        assert_eq!(a["dlt_version"], "1.33.0");
        assert_eq!(a["schema_version_hash"], schema["version_hash"]);
        assert_eq!(a["batch"], report["batch"]);
        assert_eq!(a["started_at"], report["started_at"]);
        assert_eq!(a["finished_at"], report["finished_at"]);

        let edges = of_type(&records, "relation", "runs");
        assert_eq!(edges.len(), 1);
        assert_eq!(edges[0]["from"], run_key(load_id));
        assert_eq!(edges[0]["to"], json!({"key": PIPELINE_KEY}));
        assert_eq!(edges[0]["attributes"]["status"], "loaded");
        assert_eq!(edges[0]["attributes"]["tables"], report["tables"]);
    }
}

/// Validation item 3: a real load gives the pipeline, its 7 Bronze tables by
/// locator (the first day's load the 6 that had data by then: no returns
/// yet) and one job run per load ID.
#[test]
fn seven_bronze_tables_and_one_run_per_load() {
    let mut per_load = Vec::new();
    let mut runs = BTreeSet::new();
    for load_id in LOADS {
        let records = extract(load_id);
        let mut tables = BTreeSet::new();
        for w in of_type(&records, "relation", "writes") {
            let t = &w["to"]["table"];
            tables.insert(format!(
                "{}/{}.{}",
                t["catalog"].as_str().unwrap(),
                t["namespace"][0].as_str().unwrap(),
                t["name"].as_str().unwrap()
            ));
        }
        per_load.push(tables);
        for r in of_type(&records, "resource", "job-run") {
            runs.insert(r["key"].as_str().unwrap().to_owned());
        }
    }
    let mut expected: BTreeSet<String> = [
        "customers",
        "order_items",
        "orders",
        "payments",
        "products",
        "returns",
        "stores",
    ]
    .iter()
    .map(|t| format!("playground/bronze.raw_{t}"))
    .collect();
    assert_eq!(per_load[1], expected);
    expected.remove("playground/bronze.raw_returns");
    assert_eq!(per_load[0], expected);
    let expected: BTreeSet<String> = LOADS.iter().map(|l| run_key(l)).collect();
    assert_eq!(runs, expected);
}

/// Provenance on every record; no host path and no credential.
#[test]
fn provenance_and_privacy() {
    let load_id = LOADS[1];
    let text = String::from_utf8(extract_bytes(load_id)).unwrap();
    for line in text.lines() {
        let r: Value = serde_json::from_str(line).unwrap();
        let prov = r["provenance"].as_array().unwrap();
        assert!(!prov.is_empty(), "{line}");
        for p in prov {
            assert_eq!(p["read_at"], READ_AT);
            assert_eq!(p["sha256"].as_str().unwrap().len(), 64);
            assert_eq!(p["tool"], "dlt");
            assert_eq!(p["tool_version"], "1.33.0");
        }
    }
    let sha = |name: &str| {
        morrow_glow_connector_sdk::sha256::hex_digest(
            &std::fs::read(run_dir(load_id).join(name)).unwrap(),
        )
    };
    assert!(text.contains(&format!(
        r#"{{"artifact":"load.json","sha256":"{}","schema_version":"morrow-glow/dlt-load-report/v1","tool":"dlt","tool_version":"1.33.0","read_at":"{READ_AT}"}}"#,
        sha("load.json")
    )));
    assert!(text.contains(&format!(
        r#"{{"artifact":"synthetic_retail.schema.json","sha256":"{}","schema_version":"dlt-schema-engine/v11","tool":"dlt","tool_version":"1.33.0","read_at":"{READ_AT}"}}"#,
        sha("synthetic_retail.schema.json")
    )));
    for needle in [
        "/tmp/",
        "credentials",
        "secret",
        "rustfs",
        "polaris",
        env!("CARGO_MANIFEST_DIR"),
    ] {
        assert!(!text.contains(needle), "{needle}");
    }
}

/// Validation item 6 (part): the same inputs give the same bytes, and the
/// output equals the recorded output.
#[test]
fn same_bytes_and_recorded_output() {
    for load_id in LOADS {
        let first = extract_bytes(load_id);
        assert_eq!(first, extract_bytes(load_id), "{load_id}");
        let expected = fixtures().join(format!("{load_id}.expected.jsonl"));
        if std::env::var_os("MG_WRITE_EXPECTED").is_some() {
            std::fs::write(&expected, &first).unwrap();
        }
        let recorded = std::fs::read(&expected).unwrap_or_default();
        assert!(
            recorded == first,
            "{load_id}: output differs from {}; review the difference, then write it with MG_WRITE_EXPECTED=1",
            expected.display()
        );
    }
}
