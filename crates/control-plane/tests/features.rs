//! The optional features and the progress of the one that is installed in the
//! background.

use morrow_glow_control_plane::features::{PROGRESS_FILE, features};
use morrow_glow_control_plane::store::{Snapshot, Sources};
use std::path::Path;
use std::time::{Duration, SystemTime};

fn sources(engine: Option<&Path>, chosen: &[&str]) -> Sources {
    Sources {
        dbt: None,
        dbt_docs: None,
        dlt_runs: None,
        ontology: None,
        open_ontologies: engine.map(Path::to_path_buf),
        features: chosen.iter().map(|f| (*f).to_owned()).collect(),
        environment: "test".to_owned(),
    }
}

/// `name state percent` of each feature.
fn shown(sources: &Sources) -> Vec<String> {
    features(sources, &Snapshot::default())["features"]
        .as_array()
        .expect("a list")
        .iter()
        .map(|f| {
            format!(
                "{} {} {}",
                f["name"].as_str().expect("name"),
                f["state"].as_str().expect("state"),
                f["percent"]
            )
        })
        .collect()
}

#[test]
fn a_feature_that_was_not_chosen_is_not_installed() {
    assert_eq!(
        shown(&sources(Some(Path::new("/dev/null")), &[])),
        ["metrics not_installed null", "ontology not_installed null"]
    );
    assert_eq!(
        shown(&sources(None, &["metrics", "ontology"])),
        ["metrics installed null", "ontology not_installed null"]
    );
}

#[test]
fn the_ontology_shows_its_progress_until_the_engine_is_there() {
    let dir = std::env::temp_dir().join(format!("mg-cp-features-{}", std::process::id()));
    std::fs::create_dir_all(&dir).expect("directory");
    let engine = dir.join("open-ontologies");
    let sources = sources(Some(&engine), &["ontology"]);
    let file = dir.join(PROGRESS_FILE);
    let state = |text: &str| {
        std::fs::write(&file, text).expect("written");
        shown(&sources)[1].clone()
    };
    assert_eq!(shown(&sources)[1], "ontology not_installed null");
    assert_eq!(
        state(r#"{"state":"installing","percent":42}"#),
        "ontology installing 42"
    );
    assert_eq!(
        state(r#"{"state":"failed","percent":420}"#),
        "ontology failed 100"
    );
    for odd in ["", "{", "[]", r#"{"state":"gone"}"#, &" ".repeat(2000)] {
        assert_eq!(state(odd), "ontology not_installed null", "{odd:?}");
    }
    // Nobody wrote for minutes: the installation ended.
    state(r#"{"state":"installing","percent":42}"#);
    std::fs::File::options()
        .write(true)
        .open(&file)
        .and_then(|f| f.set_modified(SystemTime::now() - Duration::from_secs(300)))
        .expect("aged");
    assert_eq!(shown(&sources)[1], "ontology stopped 42");
    std::fs::write(&engine, "").expect("engine");
    assert_eq!(shown(&sources)[1], "ontology installed null");
    std::fs::remove_dir_all(&dir).expect("removed");
}
