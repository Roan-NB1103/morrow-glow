//! The store reads the newest run directories and rereads them on change.

mod common;

use common::{Scratch, no_sources};
use morrow_glow_control_plane::Store;
use std::sync::Arc;

#[test]
fn reads_the_runs_newest_first_and_ignores_other_directories() {
    let scratch = Scratch::new("store-read");
    scratch.dbt_run("failure", "dbt_build-aaaaaaa-0000001", 600);
    scratch.dbt_run("success", "dbt_build-bbbbbbb-0000002", 60);
    for other in [
        "not-a-run",
        "dbt_build-AAAAAAA-0000003",
        "dbt_build-aaaaaa-0000004",
    ] {
        std::fs::create_dir(scratch.0.join("dbt-runs").join(other)).expect("dir");
    }
    scratch.dlt_runs();
    let snapshot = Store::new(scratch.sources()).snapshot();
    assert!(snapshot.problems.is_empty(), "{:?}", snapshot.problems);
    let dirs: Vec<&str> = snapshot.dbt_runs.iter().map(|r| r.dir.as_str()).collect();
    assert_eq!(
        dirs,
        ["dbt_build-bbbbbbb-0000002", "dbt_build-aaaaaaa-0000001"]
    );
    let loads: Vec<&str> = snapshot.dlt_loads.iter().map(|r| r.dir.as_str()).collect();
    assert_eq!(loads, ["1797383743.51439", "1797383734.369817"]);
    let newest = &snapshot.dbt_runs[0].records;
    assert!(
        newest
            .iter()
            .any(|r| r["kind"] == "job-run" && r["attributes"]["outcome"] == "success")
    );
    assert!(newest.iter().filter(|r| r["kind"] == "dbt-model").count() > 10);
}

#[test]
fn caches_until_a_run_changes_and_reports_what_cannot_be_read() {
    let scratch = Scratch::new("store-change");
    scratch.dbt_run("success", "dbt_build-ccccccc-0000003", 120);
    let store = Store::new(scratch.sources());
    let first = store.snapshot();
    assert!(
        Arc::ptr_eq(&first, &store.snapshot()),
        "unchanged runs are cached"
    );
    assert_eq!(
        (first.dbt_runs.len(), first.dlt_loads.len()),
        (1, 0),
        "no dlt directory is empty"
    );

    let broken = scratch.0.join("dbt-runs/dbt_build-ddddddd-0000004");
    std::fs::create_dir(&broken).expect("dir");
    std::fs::write(broken.join("manifest.json"), "{").expect("write");
    let second = store.snapshot();
    assert!(!Arc::ptr_eq(&first, &second), "a new run directory is read");
    assert_eq!(second.dbt_runs.len(), 1);
    assert_eq!(second.problems.len(), 1, "{:?}", second.problems);
    let problem = &second.problems[0];
    assert_eq!(
        (problem["source"].as_str(), problem["dir"].as_str()),
        (Some("dbt"), Some("dbt_build-ddddddd-0000004"))
    );
    assert_eq!(problem["artifact"], "manifest.json");
}

#[test]
fn sources_that_are_not_configured_give_an_empty_snapshot() {
    let snapshot = Store::new(no_sources()).snapshot();
    assert!(
        snapshot.dbt_runs.is_empty()
            && snapshot.dlt_loads.is_empty()
            && snapshot.problems.is_empty()
    );
}
