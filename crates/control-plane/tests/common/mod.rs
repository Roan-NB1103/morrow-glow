//! Run directories for the tests, from the connectors' fixtures of real demo
//! runs (dbt 2026-12-13, dlt 2026-12-16).

#![allow(dead_code)] // each test file uses part of this module

pub mod fake;

use morrow_glow_control_plane::{DbtSource, Sources};
use std::fs::{self, File};
use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime};

const DBT: &str = "../../connectors/dbt/tests/fixtures/demo-2026-12-13";
const DLT: &str = "../../connectors/dlt/tests/fixtures/demo-2026-12-16/runs";
const CATALOGS: &str = "../../demo/dbt/catalogs.yml";

/// A fresh directory with `dbt-runs/` and `dlt-runs/`, removed when dropped.
pub struct Scratch(pub PathBuf);

impl Scratch {
    pub fn new(name: &str) -> Self {
        let dir = std::env::temp_dir().join(format!("mg-cp-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(dir.join("dbt-runs")).expect("scratch");
        Self(dir)
    }

    pub fn sources(&self) -> Sources {
        Sources {
            dbt: Some(DbtSource {
                runs: self.0.join("dbt-runs"),
                catalogs: PathBuf::from(CATALOGS),
            }),
            dbt_docs: Some(self.0.join("dbt-runs/docs")),
            dlt_runs: Some(self.0.join("dlt-runs")),
            ontology: None,
            open_ontologies: None,
            features: morrow_glow_control_plane::features::ALL
                .map(str::to_owned)
                .to_vec(),
            environment: "playground".to_owned(),
        }
    }

    /// Copies the dbt fixture run `fixture` (`success` or `failure`) as the
    /// dagster-dbt run directory `name`, modified `age_secs` ago.
    pub fn dbt_run(&self, fixture: &str, name: &str, age_secs: u64) -> PathBuf {
        let dir = self.0.join("dbt-runs").join(name);
        fs::create_dir_all(&dir).expect("run dir");
        for file in ["manifest.json", "run_results.json"] {
            fs::copy(Path::new(DBT).join(fixture).join(file), dir.join(file)).expect("copy");
        }
        let time = SystemTime::now() - Duration::from_secs(age_secs);
        File::open(&dir)
            .and_then(|d| d.set_modified(time))
            .expect("mtime");
        dir
    }

    /// Copies the dlt fixture's two loads of `synthetic_retail_bronze`.
    pub fn dlt_runs(&self) {
        copy_tree(Path::new(DLT), &self.0.join("dlt-runs"));
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

pub fn no_sources() -> Sources {
    Sources {
        dbt: None,
        dbt_docs: None,
        dlt_runs: None,
        ontology: None,
        open_ontologies: None,
        features: morrow_glow_control_plane::features::ALL
            .map(str::to_owned)
            .to_vec(),
        environment: "playground".to_owned(),
    }
}

fn copy_tree(from: &Path, to: &Path) {
    fs::create_dir_all(to).expect("dir");
    for entry in fs::read_dir(from).expect("read_dir").map(Result::unwrap) {
        let target = to.join(entry.file_name());
        if entry.file_type().expect("type").is_dir() {
            copy_tree(&entry.path(), &target);
        } else {
            fs::copy(entry.path(), target).expect("copy");
        }
    }
}
