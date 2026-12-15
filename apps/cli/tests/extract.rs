//! `extract dbt` run as a user would (ADR-0014 validation items 5 and 6).

use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

const BIN: &str = env!("CARGO_BIN_EXE_morrow-glow");
const READ_AT: &str = "2026-12-13T13:00:00Z";

fn repo() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../..")
}

fn fixtures() -> PathBuf {
    repo().join("connectors/dbt/tests/fixtures/demo-2026-12-13")
}

fn args(target: &Path, extra: &[&str]) -> Vec<String> {
    let mut a: Vec<String> = [
        "extract",
        "dbt",
        "--environment",
        "playground",
        "--target-dir",
    ]
    .iter()
    .map(|s| (*s).to_owned())
    .collect();
    a.push(target.display().to_string());
    a.push("--catalogs".into());
    a.push(repo().join("demo/dbt/catalogs.yml").display().to_string());
    a.extend(extra.iter().map(|s| (*s).to_owned()));
    a
}

fn run(args: &[String]) -> Output {
    Command::new(BIN).args(args).output().unwrap()
}

fn error_line(out: &Output) -> serde_json::Value {
    let stderr = String::from_utf8(out.stderr.clone()).unwrap();
    assert_eq!(stderr.lines().count(), 1, "{stderr}");
    serde_json::from_str(stderr.trim_end()).unwrap()
}

#[test]
fn prints_the_recorded_records() {
    for run_name in ["success", "failure"] {
        let out = run(&args(&fixtures().join(run_name), &["--read-at", READ_AT]));
        assert_eq!(
            out.status.code(),
            Some(0),
            "{}",
            String::from_utf8_lossy(&out.stderr)
        );
        assert!(out.stderr.is_empty());
        let expected = fs::read(fixtures().join(format!("{run_name}.expected.jsonl"))).unwrap();
        assert!(out.stdout == expected, "{run_name}");
    }
}

#[test]
fn without_read_at_only_the_read_time_differs() {
    let out = run(&args(&fixtures().join("success"), &[]));
    assert_eq!(out.status.code(), Some(0));
    let text = String::from_utf8(out.stdout).unwrap();
    let mut stamps = std::collections::BTreeSet::new();
    let mut rest = text.as_str();
    while let Some(i) = rest.find("\"read_at\":\"") {
        let start = i + 11;
        stamps.insert(rest[start..start + 20].to_owned());
        rest = &rest[start + 20..];
    }
    assert_eq!(stamps.len(), 1, "one read time: {stamps:?}");
    let stamp = stamps.into_iter().next().unwrap();
    assert!(stamp.as_str() > "2026-12-13T00:00:00Z");
    let expected = fs::read_to_string(fixtures().join("success.expected.jsonl")).unwrap();
    assert_eq!(text.replace(&stamp, READ_AT), expected);
}

#[test]
fn a_refused_artifact_prints_only_an_error() {
    let dir = std::env::temp_dir().join(format!("mg-cli-extract-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    let manifest = fs::read_to_string(fixtures().join("success/manifest.json")).unwrap();
    fs::write(
        dir.join("manifest.json"),
        manifest.replacen("manifest/v12.json", "manifest/v13.json", 1),
    )
    .unwrap();
    fs::copy(
        fixtures().join("success/run_results.json"),
        dir.join("run_results.json"),
    )
    .unwrap();
    let out = run(&args(&dir, &["--read-at", READ_AT]));
    fs::remove_dir_all(&dir).unwrap();
    assert_eq!(out.status.code(), Some(1));
    assert!(out.stdout.is_empty());
    let e = error_line(&out);
    assert_eq!(e["error"]["code"], "schema_version");
    assert_eq!(e["error"]["artifact"], "manifest.json");

    let out = run(&args(&fixtures().join("no-such-run"), &[]));
    assert_eq!(out.status.code(), Some(1));
    assert!(out.stdout.is_empty());
    assert_eq!(error_line(&out)["error"]["code"], "not_found");
}

#[test]
fn usage_errors_exit_2() {
    let out = run(&args(
        &fixtures().join("success"),
        &["--read-at", "yesterday"],
    ));
    assert_eq!(out.status.code(), Some(2));
    assert!(out.stdout.is_empty());
    let out = Command::new(BIN)
        .args(["extract", "dbt", "--target-dir", "x"])
        .output()
        .unwrap();
    assert_eq!(out.status.code(), Some(2));
    assert!(String::from_utf8_lossy(&out.stderr).contains("--catalogs is required"));
}

/// Validation item 6: the extractor needs no network. In a network
/// namespace of its own (`unshare -rn`: no interface but a loopback that is
/// down) it prints the same bytes. Skipped, with a note, where the kernel or
/// its policy refuses unprivileged user namespaces.
#[test]
fn runs_without_network() {
    let probe = Command::new("unshare").args(["-rn", "true"]).output();
    if !matches!(&probe, Ok(o) if o.status.success()) {
        eprintln!("skipped: `unshare -rn` is not available here");
        return;
    }
    let mut a = vec!["-rn".to_owned(), BIN.to_owned()];
    a.extend(args(&fixtures().join("success"), &["--read-at", READ_AT]));
    let out = Command::new("unshare").args(&a).output().unwrap();
    assert_eq!(
        out.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    let expected = fs::read(fixtures().join("success.expected.jsonl")).unwrap();
    assert!(out.stdout == expected);
}
