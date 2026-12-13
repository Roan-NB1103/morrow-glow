//! `extract dlt` run as a user would (ADR-0014 validation items 3, 5 and 6),
//! and the join with `extract dbt`: the tables dlt writes are, locator for
//! locator, the sources the dbt project reads.

use serde_json::Value;
use std::collections::BTreeSet;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

const BIN: &str = env!("CARGO_BIN_EXE_morrow-glow");
const READ_AT: &str = "2026-12-13T21:00:00Z";
const LOADS: [&str; 2] = ["1797192890.6910584", "1797192900.3622572"];

fn repo() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../..")
}

fn fixtures() -> PathBuf {
    repo().join("connectors/dlt/tests/fixtures/demo-2026-12-13")
}

fn run_dir(load_id: &str) -> PathBuf {
    fixtures()
        .join("runs/synthetic_retail_bronze")
        .join(load_id)
}

fn args(run_dir: &Path, extra: &[&str]) -> Vec<String> {
    let mut a: Vec<String> = ["extract", "dlt", "--environment", "playground", "--run-dir"]
        .iter()
        .map(|s| (*s).to_owned())
        .collect();
    a.push(run_dir.display().to_string());
    a.extend(extra.iter().map(|s| (*s).to_owned()));
    a
}

fn run(args: &[String]) -> Output {
    Command::new(BIN).args(args).output().unwrap()
}

fn records(out: &Output) -> Vec<Value> {
    assert_eq!(
        out.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    String::from_utf8(out.stdout.clone())
        .unwrap()
        .lines()
        .map(|l| serde_json::from_str(l).unwrap())
        .collect()
}

fn error_line(out: &Output) -> Value {
    let stderr = String::from_utf8(out.stderr.clone()).unwrap();
    assert_eq!(stderr.lines().count(), 1, "{stderr}");
    serde_json::from_str(stderr.trim_end()).unwrap()
}

#[test]
fn prints_the_recorded_records() {
    for load_id in LOADS {
        let out = run(&args(&run_dir(load_id), &["--read-at", READ_AT]));
        assert_eq!(
            out.status.code(),
            Some(0),
            "{}",
            String::from_utf8_lossy(&out.stderr)
        );
        assert!(out.stderr.is_empty());
        let expected = fs::read(fixtures().join(format!("{load_id}.expected.jsonl"))).unwrap();
        assert!(out.stdout == expected, "{load_id}");
    }
}

/// The `to` of every `writes` relation of the two loads equals the `to` of a
/// `refers_to` relation of the dbt project, and the other way round: 7 Bronze
/// tables, the same locator JSON on both sides, both unresolved.
#[test]
fn the_tables_dlt_writes_are_the_sources_dbt_reads() {
    let relation_targets = |records: &[Value], kind: &str| -> BTreeSet<String> {
        records
            .iter()
            .filter(|r| r["record"] == "relation" && r["type"] == kind)
            .map(|r| r["to"].to_string())
            .collect()
    };
    let mut written = BTreeSet::new();
    for load_id in LOADS {
        let out = run(&args(&run_dir(load_id), &["--read-at", READ_AT]));
        written.extend(relation_targets(&records(&out), "writes"));
    }
    let dbt = Command::new(BIN)
        .args([
            "extract",
            "dbt",
            "--environment",
            "playground",
            "--target-dir",
        ])
        .arg(repo().join("connectors/dbt/tests/fixtures/demo-2026-12-13/success"))
        .arg("--catalogs")
        .arg(repo().join("demo/dbt/catalogs.yml"))
        .args(["--read-at", READ_AT])
        .output()
        .unwrap();
    let read = relation_targets(&records(&dbt), "refers_to");
    assert_eq!(written.len(), 7, "{written:?}");
    assert_eq!(written, read);
    for target in &written {
        let t: Value = serde_json::from_str(target).unwrap();
        assert_eq!(t["resolution"], "unresolved");
        assert_eq!(t["table"]["catalog"], "playground");
        assert_eq!(t["table"]["namespace"], serde_json::json!(["bronze"]));
    }
}

#[test]
fn a_refused_run_prints_only_an_error() {
    let dir = std::env::temp_dir().join(format!("mg-cli-extract-dlt-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    let report = fs::read_to_string(run_dir(LOADS[0]).join("load.json")).unwrap();
    fs::write(
        dir.join("load.json"),
        report.replacen("\"format_version\": 1", "\"format_version\": 2", 1),
    )
    .unwrap();
    fs::copy(
        run_dir(LOADS[0]).join("synthetic_retail.schema.json"),
        dir.join("synthetic_retail.schema.json"),
    )
    .unwrap();
    let out = run(&args(&dir, &["--read-at", READ_AT]));
    fs::remove_dir_all(&dir).unwrap();
    assert_eq!(out.status.code(), Some(1));
    assert!(out.stdout.is_empty());
    let e = error_line(&out);
    assert_eq!(e["error"]["code"], "schema_version");
    assert_eq!(e["error"]["artifact"], "load.json");

    let out = run(&args(&fixtures().join("runs/no-such-load"), &[]));
    assert_eq!(out.status.code(), Some(1));
    assert!(out.stdout.is_empty());
    assert_eq!(error_line(&out)["error"]["code"], "not_found");
}

#[test]
fn usage_errors_exit_2() {
    let out = Command::new(BIN)
        .args(["extract", "dlt", "--run-dir", "x"])
        .output()
        .unwrap();
    assert_eq!(out.status.code(), Some(2));
    assert!(out.stdout.is_empty());
    assert!(String::from_utf8_lossy(&out.stderr).contains("--environment is required"));
    let out = run(&args(&run_dir(LOADS[0]), &["--target-dir", "x"]));
    assert_eq!(out.status.code(), Some(2));
    assert!(out.stdout.is_empty());
}

/// Validation item 6: as for `extract dbt`, the same bytes in a network
/// namespace of its own. Skipped, with a note, where unprivileged user
/// namespaces are refused.
#[test]
fn runs_without_network() {
    let probe = Command::new("unshare").args(["-rn", "true"]).output();
    if !matches!(&probe, Ok(o) if o.status.success()) {
        eprintln!("skipped: `unshare -rn` is not available here");
        return;
    }
    let mut a = vec!["-rn".to_owned(), BIN.to_owned()];
    a.extend(args(&run_dir(LOADS[1]), &["--read-at", READ_AT]));
    let out = Command::new("unshare").args(&a).output().unwrap();
    assert_eq!(
        out.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    let expected = fs::read(fixtures().join(format!("{}.expected.jsonl", LOADS[1]))).unwrap();
    assert!(out.stdout == expected);
}
