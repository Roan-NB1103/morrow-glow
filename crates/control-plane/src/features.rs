//! `GET /api/v1/features`: the optional features of this installation and how
//! far each is.
//!
//! `morrow-glow up` chooses the features (`--features`). The ontology's engine
//! takes minutes to compile, so `up` installs it in the background while the
//! rest already runs: it writes its progress beside the place of the engine
//! and puts the finished engine there, in a directory that is mounted here
//! read-only. The engine is used as soon as it is there.

use crate::store::{Snapshot, Sources};
use serde_json::{Value, json};
use std::path::Path;
use std::time::Duration;

pub const METRICS: &str = "metrics";
pub const ONTOLOGY: &str = "ontology";
/// Every optional feature; all are on unless `--features` names fewer.
pub const ALL: [&str; 2] = [METRICS, ONTOLOGY];

/// The progress that `morrow-glow up` writes, beside the engine:
/// `{"state": "installing" | "failed" | "stopped", "percent": 42}`.
pub const PROGRESS_FILE: &str = "install.json";
/// The progress is written every few seconds, also while nothing changes. An
/// older one means that the installation ended without a word, for example
/// with the computer.
const SILENT: Duration = Duration::from_secs(60);
/// The file is one short line; more is not ours.
const PROGRESS_MAX_BYTES: u64 = 1024;
const PERCENT_MAX: u64 = 100;

pub fn features(sources: &Sources, _snapshot: &Snapshot) -> Value {
    let list: Vec<Value> = ALL
        .iter()
        .map(|name| {
            let (state, percent) = match (sources.has(name), *name) {
                (false, _) => ("not_installed", None),
                (true, ONTOLOGY) => ontology(sources),
                (true, _) => ("installed", None),
            };
            json!({ "name": name, "state": state, "percent": percent })
        })
        .collect();
    json!({ "features": list })
}

fn ontology(sources: &Sources) -> (&'static str, Option<u64>) {
    let Some(engine) = &sources.open_ontologies else {
        return ("not_installed", None);
    };
    if engine.exists() {
        return ("installed", None);
    }
    progress(&engine.with_file_name(PROGRESS_FILE)).unwrap_or(("not_installed", None))
}

fn progress(file: &Path) -> Option<(&'static str, Option<u64>)> {
    let meta = std::fs::metadata(file).ok()?;
    if meta.len() > PROGRESS_MAX_BYTES {
        return None;
    }
    let written: Value = serde_json::from_slice(&std::fs::read(file).ok()?).ok()?;
    let percent = written["percent"].as_u64().map(|p| p.min(PERCENT_MAX));
    let silent = meta
        .modified()
        .ok()
        .and_then(|time| time.elapsed().ok())
        .is_some_and(|age| age > SILENT);
    match written["state"].as_str()? {
        "installing" if silent => Some(("stopped", percent)),
        "installing" => Some(("installing", percent)),
        "failed" => Some(("failed", percent)),
        "stopped" => Some(("stopped", percent)),
        _ => None,
    }
}
