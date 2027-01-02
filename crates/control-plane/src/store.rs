//! The metadata the API serves: the ADR-0014 extractors' records, read from
//! the tools' run artifacts (the connector pattern of DataHub and
//! OpenMetadata). An in-memory snapshot for the local demo mode; the
//! PostgreSQL registry (ADR-0007) replaces it later.

use morrow_glow_connector_dbt::{CatalogMap, DbtArtifacts};
use morrow_glow_connector_dlt::DltRun;
use morrow_glow_connector_sdk::{ArtifactSource, ExtractError, Timestamp};
use morrow_glow_defaults::{DBT_OP_NAME_MAX_CHARS, DBT_RUN_DIR_HEX_CHARS};
use serde_json::Value;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, PoisonError};
use std::time::SystemTime;

/// The newest run directories read; older ones are left out.
pub const MAX_DBT_RUNS: usize = 20;
pub const MAX_DLT_LOADS: usize = 100;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Sources {
    pub dbt: Option<DbtSource>,
    /// The dbt docs site (demo/dagster/scripts/dbt_docs.py).
    pub dbt_docs: Option<PathBuf>,
    /// The dlt run reports: `<pipeline>/<load id>/load.json`.
    pub dlt_runs: Option<PathBuf>,
    /// The project's ontology (Turtle), read through Open Ontologies.
    pub ontology: Option<PathBuf>,
    /// The pinned `open-ontologies` binary.
    pub open_ontologies: Option<PathBuf>,
    /// The optional features of this installation (`features.rs`).
    pub features: Vec<String>,
    pub environment: String,
}

impl Sources {
    pub fn has(&self, feature: &str) -> bool {
        self.features.iter().any(|f| f == feature)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DbtSource {
    /// dagster-dbt's run directories (`DBT_TARGET_PATH`): `<op>-<7 hex>-<7 hex>/`.
    pub runs: PathBuf,
    /// The dbt project's `catalogs.yml`.
    pub catalogs: PathBuf,
}

/// One run directory's records, as the extractors write them (JSON lines).
#[derive(Debug, Default)]
pub struct Run {
    pub dir: String,
    pub records: Vec<Value>,
}

#[derive(Debug, Default)]
pub struct Snapshot {
    /// Newest first.
    pub dbt_runs: Vec<Run>,
    pub dlt_loads: Vec<Run>,
    /// What could not be read: `{source, dir, code, artifact, message}`.
    pub problems: Vec<Value>,
}

type Fingerprint = Vec<(PathBuf, Option<SystemTime>)>;

/// Reads the sources again only when their run directories changed.
pub struct Store {
    sources: Sources,
    cache: Mutex<Option<(Fingerprint, Arc<Snapshot>)>>,
}

impl Store {
    pub fn new(sources: Sources) -> Self {
        Self {
            sources,
            cache: Mutex::new(None),
        }
    }

    pub fn sources(&self) -> &Sources {
        &self.sources
    }

    /// Blocking: reads files. Call it from `spawn_blocking`.
    pub fn snapshot(&self) -> Arc<Snapshot> {
        let dbt = self
            .sources
            .dbt
            .as_ref()
            .map(|s| dbt_run_dirs(&s.runs))
            .unwrap_or_default();
        let dlt = self
            .sources
            .dlt_runs
            .as_deref()
            .map(dlt_load_dirs)
            .unwrap_or_default();
        let fingerprint: Fingerprint = dbt
            .iter()
            .chain(&dlt)
            .map(|d| (d.clone(), modified(d)))
            .collect();
        let mut cache = self.cache.lock().unwrap_or_else(PoisonError::into_inner);
        if let Some((cached, snapshot)) = cache.as_ref()
            && *cached == fingerprint
        {
            return Arc::clone(snapshot);
        }
        let snapshot = Arc::new(self.read(&dbt, &dlt));
        *cache = Some((fingerprint, Arc::clone(&snapshot)));
        snapshot
    }

    fn read(&self, dbt: &[PathBuf], dlt: &[PathBuf]) -> Snapshot {
        let env = &self.sources.environment;
        let mut problems = Vec::new();
        let dbt_runs = match &self.sources.dbt {
            None => Vec::new(),
            Some(source) => match CatalogMap::read(&source.catalogs) {
                Ok(map) => runs(dbt, "dbt", &mut problems, |d| {
                    DbtArtifacts::new(d, map.clone(), env)
                }),
                Err(e) => {
                    problems.push(problem("dbt", &source.catalogs, &e));
                    Vec::new()
                }
            },
        };
        let dlt_loads = runs(dlt, "dlt", &mut problems, |d| DltRun::new(d, env));
        Snapshot {
            dbt_runs,
            dlt_loads,
            problems,
        }
    }
}

/// Each directory's records, or a problem.
fn runs<S: ArtifactSource>(
    dirs: &[PathBuf],
    source: &str,
    problems: &mut Vec<Value>,
    open: impl Fn(&Path) -> Result<S, ExtractError>,
) -> Vec<Run> {
    let read_at = Timestamp::now();
    let mut out = Vec::new();
    for dir in dirs {
        match open(dir).and_then(|s| s.extract(read_at)) {
            Ok(records) => {
                let lines = records.to_json_lines();
                let records = lines
                    .split(|b| *b == b'\n')
                    .filter_map(|l| serde_json::from_slice(l).ok());
                out.push(Run {
                    dir: name(dir),
                    records: records.collect(),
                });
            }
            Err(e) => problems.push(problem(source, dir, &e)),
        }
    }
    out
}

fn problem(source: &str, dir: &Path, error: &ExtractError) -> Value {
    let mut value: Value = serde_json::from_str(&error.to_json_line()).unwrap_or_default();
    let mut detail = value.get_mut("error").map(Value::take).unwrap_or_default();
    if let Some(map) = detail.as_object_mut() {
        map.insert("source".into(), source.into());
        map.insert("dir".into(), name(dir).into());
    }
    detail
}

fn name(dir: &Path) -> String {
    dir.file_name()
        .map(|n| n.to_string_lossy().into_owned())
        .unwrap_or_default()
}

fn modified(path: &Path) -> Option<SystemTime> {
    std::fs::symlink_metadata(path)
        .and_then(|m| m.modified())
        .ok()
}

/// Real directories (no symbolic links) directly in `dir`.
fn subdirs(dir: &Path) -> Vec<(String, PathBuf)> {
    let Ok(entries) = std::fs::read_dir(dir) else {
        return Vec::new();
    };
    entries
        .filter_map(Result::ok)
        .filter(|e| e.file_type().is_ok_and(|t| t.is_dir()))
        .filter_map(|e| Some((e.file_name().into_string().ok()?, e.path())))
        .collect()
}

/// A dbt run directory, `<op name>-<run id prefix>-<random prefix>`, with the
/// lengths of config/defaults.env, which demo/dagster/scripts/dbt_runs.py
/// (`RUN_DIR`) reads too.
fn is_dbt_run(name: &str) -> bool {
    let hex = |p: &str| {
        p.len() == DBT_RUN_DIR_HEX_CHARS
            && p.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
    };
    let word = |p: &str| {
        (1..=DBT_OP_NAME_MAX_CHARS).contains(&p.len())
            && p.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
    };
    let parts: Vec<&str> = name.rsplitn(3, '-').collect(); // the three parts above, from the end
    match parts[..] {
        [b, a, op] => hex(a) && hex(b) && word(op),
        _ => false,
    }
}

/// Newest first by modification time.
fn dbt_run_dirs(root: &Path) -> Vec<PathBuf> {
    let mut runs: Vec<_> = subdirs(root)
        .into_iter()
        .filter(|(n, _)| is_dbt_run(n))
        .map(|(_, p)| (modified(&p), p))
        .collect();
    runs.sort_by(|a, b| b.cmp(a));
    runs.into_iter()
        .take(MAX_DBT_RUNS)
        .map(|(_, p)| p)
        .collect()
}

/// `<pipeline>/<load id>`, newest first by load id (a Unix timestamp).
fn dlt_load_dirs(root: &Path) -> Vec<PathBuf> {
    let load_id = |name: &str| name.parse::<f64>().ok().filter(|t| t.is_finite());
    let mut loads: Vec<(f64, PathBuf)> = subdirs(root)
        .into_iter()
        .flat_map(|(_, pipeline)| subdirs(&pipeline))
        .filter_map(|(name, path)| Some((load_id(&name)?, path)))
        .collect();
    loads.sort_by(|a, b| b.0.total_cmp(&a.0).then_with(|| b.1.cmp(&a.1)));
    loads
        .into_iter()
        .take(MAX_DLT_LOADS)
        .map(|(_, p)| p)
        .collect()
}
