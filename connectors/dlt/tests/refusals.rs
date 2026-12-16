//! ADR-0014 validation item 5 for dlt: run directories that are refused,
//! each with a structured error and no records.

use morrow_glow_connector_dlt::DltRun;
use morrow_glow_connector_sdk::{ArtifactSource, ErrorCode, MAX_ARTIFACT_BYTES, Timestamp};
use std::fs;
use std::path::{Path, PathBuf};

const LOAD_ID: &str = "1797192890.6910584";
const SCHEMA: &str = "synthetic_retail.schema.json";

fn fixture(name: &str) -> String {
    fs::read_to_string(
        Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("tests/fixtures/demo-2026-12-13/runs/synthetic_retail_bronze")
            .join(LOAD_ID)
            .join(name),
    )
    .unwrap()
}

/// A directory holding `run/` (a copy of the first load's run directory,
/// changed by `change`) and `outside/`.
fn setup(test: &str, change: impl FnOnce(&Path)) -> PathBuf {
    let base = std::env::temp_dir().join(format!("mg-dlt-refusals-{test}-{}", std::process::id()));
    let _ = fs::remove_dir_all(&base);
    fs::create_dir_all(base.join("run")).unwrap();
    fs::create_dir_all(base.join("outside")).unwrap();
    for name in ["load.json", SCHEMA] {
        fs::write(base.join("run").join(name), fixture(name)).unwrap();
    }
    change(&base.join("run"));
    base
}

fn read_at() -> Timestamp {
    Timestamp::parse("2026-12-13T21:00:00Z").unwrap()
}

fn refused(test: &str, change: impl FnOnce(&Path)) -> (ErrorCode, Option<String>) {
    let base = setup(test, change);
    let result = DltRun::new(&base.join("run"), "playground").and_then(|s| s.extract(read_at()));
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

/// Each change to `load.json` gives `code`.
fn report_refused(cases: &[(&str, &str, &str, ErrorCode)]) {
    for (test, from, to, code) in cases {
        let r = refused(test, |d| edit(d, "load.json", from, to));
        assert_eq!(r, (*code, Some("load.json".into())), "{test}");
    }
}

#[test]
fn the_unchanged_copy_is_accepted() {
    let base = setup("unchanged", |_| {});
    let records = DltRun::new(&base.join("run"), "playground")
        .unwrap()
        .extract(read_at())
        .unwrap();
    fs::remove_dir_all(&base).unwrap();
    assert_eq!((records.resources.len(), records.relations.len()), (2, 7));
}

#[test]
fn another_report_format_or_schema_engine() {
    report_refused(&[
        (
            "format-version",
            "\"format_version\": 1",
            "\"format_version\": 3",
            ErrorCode::SchemaVersion,
        ),
        (
            "format",
            "\"morrow-glow/dlt-load-report\"",
            "\"morrow-glow/other\"",
            ErrorCode::SchemaVersion,
        ),
    ]);
    let r = refused("engine", |d| {
        edit(
            d,
            SCHEMA,
            "\"engine_version\":11,",
            "\"engine_version\":12,",
        )
    });
    assert_eq!(r, (ErrorCode::SchemaVersion, Some(SCHEMA.into())));
}

#[test]
fn a_report_that_is_not_the_format() {
    report_refused(&[
        (
            "unknown-field",
            "\"dlt_version\":",
            "\"credentials\": \"x\",\n  \"dlt_version\":",
            ErrorCode::InvalidJson,
        ),
        (
            "missing-field",
            "\"dlt_version\": \"1.33.0\",",
            "",
            ErrorCode::InvalidJson,
        ),
        (
            "negative-rows",
            "\"rows\": 3,",
            "\"rows\": -3,",
            ErrorCode::InvalidJson,
        ),
        (
            "repeated-field",
            "\"status\": \"loaded\",",
            "\"status\": \"loaded\",\n  \"status\": \"loaded\",",
            ErrorCode::DuplicateKey,
        ),
    ]);
}

#[test]
fn values_the_report_may_not_hold() {
    use ErrorCode::{Inconsistent, InvalidValue};
    report_refused(&[
        (
            "failed",
            "\"status\": \"loaded\"",
            "\"status\": \"failed\"",
            InvalidValue,
        ),
        (
            "pipeline",
            "\"synthetic_retail_bronze\"",
            "\"Synthetic\"",
            InvalidValue,
        ),
        (
            "pipeline-path",
            "\"synthetic_retail_bronze\"",
            "\"../outside\"",
            InvalidValue,
        ),
        (
            "load-id",
            "\"load_id\": \"1797192890.6910584\"",
            "\"load_id\": \"1797192890\"",
            InvalidValue,
        ),
        (
            "time-without-fraction",
            "\"started_at\": \"2026-12-13T20:14:50.980211Z\"",
            "\"started_at\": \"2026-12-13T20:14:50Z\"",
            InvalidValue,
        ),
        (
            "time-not-a-date",
            "\"started_at\": \"2026-12-13T20:14:50.980211Z\"",
            "\"started_at\": \"2026-13-13T20:14:50.980211Z\"",
            InvalidValue,
        ),
        (
            "time-with-offset",
            "\"finished_at\": \"2026-12-13T20:14:52.996524Z\"",
            "\"finished_at\": \"2026-12-13T20:14:52.996524+09:00\"",
            InvalidValue,
        ),
        (
            "finished-before-started",
            "\"finished_at\": \"2026-12-13T20:14:52.996524Z\"",
            "\"finished_at\": \"2026-12-13T20:14:50.980210Z\"",
            Inconsistent,
        ),
        (
            "schema-file",
            "\"file\": \"synthetic_retail.schema.json\"",
            "\"file\": \"other.schema.json\"",
            InvalidValue,
        ),
        (
            "schema-name-path",
            "\"file\": \"synthetic_retail.schema.json\",\n    \"name\": \"synthetic_retail\"",
            "\"file\": \"../outside/s.schema.json\",\n    \"name\": \"../outside/s\"",
            InvalidValue,
        ),
        (
            "manifest-sha",
            "f14ef6d2e1fd5c039451cd356d1dc4718f6bf4d041810ea35badbe7bbb94f9ac",
            "F14EF6D2E1FD5C039451CD356D1DC4718F6BF4D041810EA35BADBE7BBB94F9AC",
            InvalidValue,
        ),
        (
            "source-sha",
            "653c99e6c4013d0ddcacbf740ac7b103b4f013925e85d5a6235bc8d435ae3664",
            "653c99e6",
            InvalidValue,
        ),
        (
            "table-name",
            "\"name\": \"raw_stores\"",
            "\"name\": \"\"",
            InvalidValue,
        ),
        (
            "table-twice",
            "\"name\": \"raw_products\"",
            "\"name\": \"raw_stores\"",
            Inconsistent,
        ),
    ]);
    let r = refused("no-tables", |d| {
        let text = fs::read_to_string(d.join("load.json")).unwrap();
        let start = text.find("\"tables\": [").unwrap();
        fs::write(
            d.join("load.json"),
            format!("{}\"tables\": []\n}}\n", &text[..start]),
        )
        .unwrap();
    });
    assert_eq!(r, (ErrorCode::InvalidValue, Some("load.json".into())));
}

#[test]
fn a_schema_that_does_not_belong_to_the_report() {
    let r = refused("hash", |d| {
        edit(
            d,
            SCHEMA,
            "\"version_hash\":\"f0YpnRLdL+bi2zgLCP3CDiFOXVGwRXE3XT+4PcI3rhA=\"",
            "\"version_hash\":\"MxI5bMoSAnuWb/Q8NhNIfDTyO4gN6j9UzUEIDmwpYIo=\"",
        )
    });
    assert_eq!(r, (ErrorCode::Inconsistent, Some(SCHEMA.into())));
    let r = refused("table-not-in-schema", |d| {
        edit(
            d,
            "load.json",
            "\"name\": \"raw_stores\"",
            "\"name\": \"raw_missing\"",
        )
    });
    assert_eq!(r, (ErrorCode::Inconsistent, Some(SCHEMA.into())));
    // In the schema, but one of dlt's own tables.
    let r = refused("dlt-table", |d| {
        edit(
            d,
            "load.json",
            "\"name\": \"raw_stores\"",
            "\"name\": \"_dlt_loads\"",
        )
    });
    assert_eq!(r, (ErrorCode::Inconsistent, Some(SCHEMA.into())));
    // In the schema, but without rows seen by dlt's normalizer.
    let r = refused("not-seen", |d| {
        let text = fs::read_to_string(d.join(SCHEMA)).unwrap();
        let at = text.find("\"raw_stores\":{").unwrap();
        let seen = at + text[at..].find("\"seen-data\":true").unwrap();
        let text = format!(
            "{}\"seen-data\":false{}",
            &text[..seen],
            &text[seen + "\"seen-data\":true".len()..]
        );
        fs::write(d.join(SCHEMA), text).unwrap();
    });
    assert_eq!(r, (ErrorCode::Inconsistent, Some(SCHEMA.into())));
    let r = refused("column-name", |d| {
        edit(
            d,
            SCHEMA,
            "\"store_id\":{",
            "\"store_id\":{\"name\":\"other\",",
        )
    });
    assert_eq!(r, (ErrorCode::Inconsistent, Some(SCHEMA.into())));
    let r = refused("repeated-table", |d| {
        edit(
            d,
            SCHEMA,
            "\"tables\":{",
            "\"tables\":{\"raw_stores\":{\"columns\":{}},",
        )
    });
    assert_eq!(r, (ErrorCode::DuplicateKey, Some(SCHEMA.into())));
}

#[test]
fn files_that_cannot_be_read() {
    let r = refused("large", |d| {
        // A sparse file: the size is checked before anything is read.
        let f = fs::File::create(d.join(SCHEMA)).unwrap();
        f.set_len(MAX_ARTIFACT_BYTES + 1).unwrap();
    });
    assert_eq!(r, (ErrorCode::TooLarge, Some(SCHEMA.into())));
    let r = refused("truncated", |d| {
        let text = fixture(SCHEMA);
        fs::write(d.join(SCHEMA), &text[..text.len() / 2]).unwrap();
    });
    assert_eq!(r, (ErrorCode::InvalidJson, Some(SCHEMA.into())));
    let r = refused("utf8", |d| {
        let mut bytes = fixture("load.json").into_bytes();
        bytes.insert(1, 0xff);
        fs::write(d.join("load.json"), bytes).unwrap();
    });
    assert_eq!(r, (ErrorCode::NotUtf8, Some("load.json".into())));
    let r = refused("link", |d| {
        fs::rename(d.join(SCHEMA), d.join("../outside").join(SCHEMA)).unwrap();
        std::os::unix::fs::symlink(format!("../outside/{SCHEMA}"), d.join(SCHEMA)).unwrap();
    });
    assert_eq!(r, (ErrorCode::OutsideDirectory, Some(SCHEMA.into())));
    let r = refused("missing-schema", |d| {
        fs::remove_file(d.join(SCHEMA)).unwrap()
    });
    assert_eq!(r, (ErrorCode::NotFound, Some(SCHEMA.into())));
    let r = refused("missing-report", |d| {
        fs::remove_file(d.join("load.json")).unwrap()
    });
    assert_eq!(r, (ErrorCode::NotFound, Some("load.json".into())));
}

#[test]
fn a_run_directory_or_environment_that_cannot_be_used() {
    let base = setup("environment", |_| {});
    let e = DltRun::new(&base.join("run"), "").err().unwrap();
    assert_eq!(e.code, ErrorCode::InvalidValue);
    let e = DltRun::new(&base.join("run/load.json"), "playground")
        .err()
        .unwrap();
    assert_eq!(e.code, ErrorCode::NotAFile);
    let e = DltRun::new(&base.join("missing"), "playground")
        .err()
        .unwrap();
    assert_eq!(e.code, ErrorCode::NotFound);
    fs::remove_dir_all(&base).unwrap();
}

// --- Version 2: each table's snapshots (ADR-0015 decision 3) -----------------

/// Turn the copy's `load.json` into version 2: one exact snapshot per table,
/// then apply `change` to the JSON value.
fn to_v2(dir: &Path, change: impl FnOnce(&mut serde_json::Value)) {
    let path = dir.join("load.json");
    let mut report: serde_json::Value =
        serde_json::from_str(&fs::read_to_string(&path).unwrap()).unwrap();
    report["format_version"] = 2.into();
    for (i, table) in report["tables"]
        .as_array_mut()
        .unwrap()
        .iter_mut()
        .enumerate()
    {
        let before = 100 * (i as i64 + 1);
        let rows = table["rows"].clone();
        table["snapshots"] = serde_json::json!({
            "rule": "dlt-load-report/v1",
            "table_uuid": format!("00000000-0000-4000-8000-{i:012x}"),
            "before": before,
            "after": before + 1,
            "chain_complete": true,
            "confidence": "exact",
            "new": [{
                "snapshot_id": before + 1,
                "parent_snapshot_id": before,
                "committed_at": "2026-12-13T20:54:51.250000Z",
                "operation": "append",
                "added_records": rows,
            }],
        });
    }
    change(&mut report);
    fs::write(&path, serde_json::to_string_pretty(&report).unwrap()).unwrap();
}

fn extract_v2(
    test: &str,
    change: impl FnOnce(&mut serde_json::Value),
) -> Result<morrow_glow_connector_sdk::Records, (ErrorCode, Option<String>)> {
    let base = setup(test, |d| to_v2(d, change));
    let result = DltRun::new(&base.join("run"), "playground").and_then(|s| s.extract(read_at()));
    fs::remove_dir_all(&base).unwrap();
    result.map_err(|e| {
        assert!(!e.message.is_empty());
        (e.code, e.artifact)
    })
}

#[test]
fn a_version_2_report_is_accepted() {
    let records = extract_v2("v2", |_| {}).unwrap();
    assert_eq!((records.resources.len(), records.relations.len()), (2, 7));
    // The checked snapshots go into the `runs` relation, unchanged.
    let runs: serde_json::Value = String::from_utf8(records.to_json_lines())
        .unwrap()
        .lines()
        .map(|l| serde_json::from_str::<serde_json::Value>(l).unwrap())
        .find(|r| r["record"] == "relation" && r["type"] == "runs")
        .unwrap();
    let first = &runs["attributes"]["tables"][0];
    assert_eq!(
        first["snapshots"],
        serde_json::json!({
            "rule": "dlt-load-report/v1",
            "table_uuid": "00000000-0000-4000-8000-000000000000",
            "before": 100,
            "after": 101,
            "chain_complete": true,
            "confidence": "exact",
            "new": [{
                "snapshot_id": 101,
                "parent_snapshot_id": 100,
                "committed_at": "2026-12-13T20:54:51.250000Z",
                "operation": "append",
                "added_records": first["rows"],
            }],
        })
    );
    // A table created by the load (no earlier snapshot), and one the load did
    // not change (no new snapshot), are accepted too.
    extract_v2("v2-created", |r| {
        let s = &mut r["tables"][0]["snapshots"];
        s["before"] = serde_json::Value::Null;
        s["new"][0]["parent_snapshot_id"] = serde_json::Value::Null;
    })
    .unwrap();
    extract_v2("v2-none", |r| {
        let s = &mut r["tables"][0]["snapshots"];
        s["after"] = s["before"].clone();
        s["new"] = serde_json::json!([]);
        s["confidence"] = "none".into();
    })
    .unwrap();
    // Two new snapshots: ambiguous, every candidate listed.
    extract_v2("v2-ambiguous", |r| {
        let s = &mut r["tables"][0]["snapshots"];
        let mut second = s["new"][0].clone();
        second["snapshot_id"] = 102.into();
        second["parent_snapshot_id"] = 101.into();
        s["new"].as_array_mut().unwrap().push(second);
        s["after"] = 102.into();
        s["confidence"] = "ambiguous".into();
    })
    .unwrap();
}

#[test]
fn version_2_snapshots_that_do_not_hold() {
    type Change = fn(&mut serde_json::Value);
    let cases: [(&str, Change, ErrorCode); 15] = [
        (
            "no-snapshots",
            |r| {
                r["tables"][0].as_object_mut().unwrap().remove("snapshots");
            },
            ErrorCode::InvalidValue,
        ),
        (
            "snapshots-in-v1",
            |r| r["format_version"] = 1.into(),
            ErrorCode::InvalidValue,
        ),
        (
            "rule",
            |r| r["tables"][0]["snapshots"]["rule"] = "other/v1".into(),
            ErrorCode::InvalidValue,
        ),
        (
            "unknown-field",
            |r| r["tables"][0]["snapshots"]["extra"] = 1.into(),
            ErrorCode::InvalidJson,
        ),
        (
            "confidence",
            |r| r["tables"][0]["snapshots"]["confidence"] = "ambiguous".into(),
            ErrorCode::Inconsistent,
        ),
        (
            "incomplete-but-exact",
            |r| r["tables"][0]["snapshots"]["chain_complete"] = false.into(),
            ErrorCode::Inconsistent,
        ),
        (
            "not-the-current",
            |r| r["tables"][0]["snapshots"]["after"] = 999.into(),
            ErrorCode::Inconsistent,
        ),
        (
            "not-after-before",
            |r| r["tables"][0]["snapshots"]["before"] = 999.into(),
            ErrorCode::Inconsistent,
        ),
        (
            "rows",
            |r| r["tables"][0]["snapshots"]["new"][0]["added_records"] = 9999.into(),
            ErrorCode::Inconsistent,
        ),
        (
            "time",
            |r| {
                r["tables"][0]["snapshots"]["new"][0]["committed_at"] = "2026-12-13 20:54:51".into()
            },
            ErrorCode::InvalidValue,
        ),
        (
            "operation",
            |r| r["tables"][0]["snapshots"]["new"][0]["operation"] = "truncate".into(),
            ErrorCode::InvalidValue,
        ),
        (
            "no-uuid",
            |r| r["tables"][0]["snapshots"]["table_uuid"] = serde_json::Value::Null,
            ErrorCode::Inconsistent,
        ),
        (
            "uuid-form",
            |r| r["tables"][0]["snapshots"]["table_uuid"] = "uuid-0".into(),
            ErrorCode::InvalidValue,
        ),
        (
            "no-snapshot-marker",
            |r| r["tables"][0]["snapshots"]["before"] = (-1).into(),
            ErrorCode::InvalidValue,
        ),
        (
            "negative-snapshot-id",
            |r| r["tables"][0]["snapshots"]["new"][0]["snapshot_id"] = (-5).into(),
            ErrorCode::InvalidValue,
        ),
    ];
    for (test, change, code) in cases {
        let got = extract_v2(test, change).expect_err(test);
        assert_eq!(got, (code, Some("load.json".into())), "{test}");
    }
    let broken = extract_v2("broken-chain", |r| {
        let s = &mut r["tables"][0]["snapshots"];
        let mut second = s["new"][0].clone();
        second["snapshot_id"] = 102.into();
        second["parent_snapshot_id"] = 555.into();
        s["new"].as_array_mut().unwrap().push(second);
        s["after"] = 102.into();
        s["confidence"] = "ambiguous".into();
    })
    .expect_err("broken-chain");
    assert_eq!(broken, (ErrorCode::Inconsistent, Some("load.json".into())));
}
