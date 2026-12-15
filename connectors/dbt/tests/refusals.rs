//! ADR-0014 validation item 5: artifacts that are refused, each with a
//! structured error and no records.

use morrow_glow_connector_dbt::{CatalogMap, DbtArtifacts};
use morrow_glow_connector_sdk::{ArtifactSource, ErrorCode, MAX_ARTIFACT_BYTES, Timestamp};
use std::fs;
use std::path::{Path, PathBuf};

fn fixture(name: &str) -> String {
    fs::read_to_string(
        Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("tests/fixtures/demo-2026-12-13/success")
            .join(name),
    )
    .unwrap()
}

/// A directory holding `target/` (a copy of the successful run's artifacts,
/// changed by `change`) and `outside/`.
fn setup(test: &str, change: impl FnOnce(&Path)) -> PathBuf {
    let base = std::env::temp_dir().join(format!("mg-dbt-refusals-{test}-{}", std::process::id()));
    let _ = fs::remove_dir_all(&base);
    fs::create_dir_all(base.join("target")).unwrap();
    fs::create_dir_all(base.join("outside")).unwrap();
    for name in ["manifest.json", "run_results.json"] {
        fs::write(base.join("target").join(name), fixture(name)).unwrap();
    }
    change(&base.join("target"));
    base
}

fn catalogs() -> CatalogMap {
    CatalogMap::read(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../../demo/dbt/catalogs.yml"))
        .unwrap()
}

fn refused(test: &str, change: impl FnOnce(&Path)) -> (ErrorCode, Option<String>) {
    let base = setup(test, change);
    let result = DbtArtifacts::new(&base.join("target"), catalogs(), "playground")
        .and_then(|s| s.extract(Timestamp::parse("2026-12-13T13:00:00Z").unwrap()));
    fs::remove_dir_all(&base).unwrap();
    let e = result.expect_err(test);
    assert!(!e.message.is_empty());
    (e.code, e.artifact)
}

fn edit(dir: &Path, name: &str, from: &str, to: &str) {
    let text = fs::read_to_string(dir.join(name)).unwrap();
    assert!(text.contains(from), "{from}");
    fs::write(dir.join(name), text.replacen(from, to, 1)).unwrap();
}

#[test]
fn the_unchanged_copy_is_accepted() {
    let base = setup("unchanged", |_| {});
    let records = DbtArtifacts::new(&base.join("target"), catalogs(), "playground")
        .unwrap()
        .extract(Timestamp::parse("2026-12-13T13:00:00Z").unwrap())
        .unwrap();
    fs::remove_dir_all(&base).unwrap();
    assert_eq!(records.resources.len(), 22);
}

#[test]
fn another_schema_version() {
    let r = refused("schema-manifest", |d| {
        edit(d, "manifest.json", "manifest/v12.json", "manifest/v13.json")
    });
    assert_eq!(r, (ErrorCode::SchemaVersion, Some("manifest.json".into())));
    let r = refused("schema-run", |d| {
        edit(
            d,
            "run_results.json",
            "run-results/v6.json",
            "run-results/v7.json",
        )
    });
    assert_eq!(
        r,
        (ErrorCode::SchemaVersion, Some("run_results.json".into()))
    );
}

#[test]
fn a_file_over_the_limit() {
    let r = refused("large", |d| {
        // A sparse file: the size is checked before anything is read.
        let f = fs::File::create(d.join("manifest.json")).unwrap();
        f.set_len(MAX_ARTIFACT_BYTES + 1).unwrap();
    });
    assert_eq!(r, (ErrorCode::TooLarge, Some("manifest.json".into())));
}

#[test]
fn invalid_json_and_utf8() {
    let r = refused("truncated", |d| {
        let text = fixture("manifest.json");
        fs::write(d.join("manifest.json"), &text[..text.len() / 2]).unwrap();
    });
    assert_eq!(r, (ErrorCode::InvalidJson, Some("manifest.json".into())));
    let r = refused("trailing", |d| {
        fs::write(
            d.join("run_results.json"),
            fixture("run_results.json") + ",",
        )
        .unwrap();
    });
    assert_eq!(r, (ErrorCode::InvalidJson, Some("run_results.json".into())));
    let r = refused("utf8", |d| {
        let mut bytes = fixture("manifest.json").into_bytes();
        bytes.insert(1, 0xff);
        fs::write(d.join("manifest.json"), bytes).unwrap();
    });
    assert_eq!(r, (ErrorCode::NotUtf8, Some("manifest.json".into())));
}

#[test]
fn a_repeated_key() {
    // The first node of the manifest a second time, at the start of `nodes`.
    let r = refused("duplicate-node", |d| {
        let text = fixture("manifest.json");
        let value: serde_json::Value = serde_json::from_str(&text).unwrap();
        let (id, node) = value["nodes"].as_object().unwrap().iter().next().unwrap();
        let entry = format!(
            "\"nodes\":{{{}:{},",
            serde_json::to_string(id).unwrap(),
            node
        );
        fs::write(
            d.join("manifest.json"),
            text.replacen("\"nodes\":{", &entry, 1),
        )
        .unwrap();
    });
    assert_eq!(r, (ErrorCode::DuplicateKey, Some("manifest.json".into())));
    let r = refused("duplicate-field", |d| {
        edit(
            d,
            "run_results.json",
            "{\"metadata\":",
            "{\"results\":[],\"metadata\":",
        )
    });
    assert_eq!(r.0, ErrorCode::DuplicateKey);
}

#[test]
fn artifacts_of_different_invocations() {
    let r = refused("invocation", |d| {
        edit(
            d,
            "run_results.json",
            "01a26f6d-e3e2-729b-80f9-08a1f664d0de",
            "01a26f6d-e3e2-729b-80f9-08a1f664d0df",
        )
    });
    assert_eq!(
        r,
        (ErrorCode::Inconsistent, Some("run_results.json".into()))
    );
}

#[test]
fn a_dependency_the_manifest_does_not_list() {
    let r = refused("dependency", |d| {
        edit(
            d,
            "manifest.json",
            "\"nodes\":[\"source.mg_retail.bronze.raw_customers\"]",
            "\"nodes\":[\"source.mg_retail.bronze.raw_missing\"]",
        )
    });
    assert_eq!(r, (ErrorCode::Inconsistent, Some("manifest.json".into())));
}

#[test]
fn links_out_of_the_directory_and_missing_files() {
    let r = refused("link", |d| {
        fs::rename(d.join("manifest.json"), d.join("../outside/manifest.json")).unwrap();
        std::os::unix::fs::symlink("../outside/manifest.json", d.join("manifest.json")).unwrap();
    });
    assert_eq!(
        r,
        (ErrorCode::OutsideDirectory, Some("manifest.json".into()))
    );
    let r = refused("missing", |d| {
        fs::remove_file(d.join("manifest.json")).unwrap()
    });
    assert_eq!(r, (ErrorCode::NotFound, Some("manifest.json".into())));
}

#[test]
fn a_parse_only_directory_has_no_run() {
    let base = setup("parse-only", |d| {
        fs::remove_file(d.join("run_results.json")).unwrap()
    });
    let records = DbtArtifacts::new(&base.join("target"), catalogs(), "playground")
        .unwrap()
        .extract(Timestamp::parse("2026-12-13T13:00:00Z").unwrap())
        .unwrap();
    fs::remove_dir_all(&base).unwrap();
    assert_eq!(records.resources.len(), 21);
    assert!(
        records
            .relations
            .iter()
            .all(|r| r.kind != morrow_glow_connector_sdk::RelationKind::Runs)
    );
}

#[test]
fn an_environment_that_is_not_a_key_part() {
    let base = setup("environment", |_| {});
    let e = DbtArtifacts::new(&base.join("target"), catalogs(), "")
        .err()
        .unwrap();
    fs::remove_dir_all(&base).unwrap();
    assert_eq!(e.code, ErrorCode::InvalidValue);
}
