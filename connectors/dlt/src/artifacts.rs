//! The two files of a dlt run directory: the run report that the demo's
//! `ingest.py` writes (`load.json`, its own format, read strictly) and dlt's
//! schema as JSON (only the parts the extractor uses; the engine version is
//! checked).

use morrow_glow_connector_sdk::UniqueMap;
use serde::Deserialize;

pub const REPORT: &str = "load.json";
pub const REPORT_FORMAT: &str = "morrow-glow/dlt-load-report";
/// Version 1 (ADR-0014) and version 2, which adds each table's snapshots
/// (ADR-0015 decision 3).
pub const REPORT_VERSIONS: [u32; 2] = [1, 2];
/// The mapping rule that version 2 names in each table's snapshots.
pub const SNAPSHOT_RULE: &str = "dlt-load-report/v1";
/// dlt's schema engine version in dlt 1.33.0 (`SCHEMA_ENGINE_VERSION`).
pub const SCHEMA_ENGINE_VERSION: u32 = 11;

/// `load.json`. Unknown fields are refused: the format is this project's own,
/// and a change comes with a new `format_version`.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Report {
    pub format: String,
    pub format_version: u32,
    pub pipeline: String,
    pub load_id: String,
    pub status: String,
    pub started_at: String,
    pub finished_at: String,
    pub dlt_version: String,
    pub destination: Destination,
    pub schema: SchemaRef,
    pub batch: BatchRef,
    pub tables: Vec<TableLoad>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Destination {
    #[serde(rename = "type")]
    pub kind: String,
    pub table_format: String,
    pub catalog: String,
    pub dataset: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SchemaRef {
    pub name: String,
    pub file: String,
    pub version_hash: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BatchRef {
    pub date: String,
    pub manifest_sha256: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TableLoad {
    pub name: String,
    pub rows: u64,
    pub source_file: String,
    pub source_sha256: String,
    /// Required in version 2, absent in version 1.
    #[serde(default)]
    pub snapshots: Option<TableSnapshots>,
}

/// The snapshots that one load committed to one table, as `ingest.py` read
/// them through the catalog before and after the load.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TableSnapshots {
    pub rule: String,
    pub table_uuid: Option<String>,
    pub before: Option<i64>,
    pub after: Option<i64>,
    pub chain_complete: bool,
    pub confidence: String,
    pub new: Vec<NewSnapshot>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NewSnapshot {
    pub snapshot_id: i64,
    pub parent_snapshot_id: Option<i64>,
    pub committed_at: String,
    pub operation: Option<String>,
    pub added_records: Option<u64>,
}

/// dlt's stored schema (`Schema.to_dict`), the parts that are read.
#[derive(Debug, Deserialize)]
pub struct DltSchema {
    pub name: String,
    pub version_hash: String,
    pub engine_version: u32,
    pub tables: UniqueMap<DltTable>,
}

#[derive(Debug, Deserialize)]
pub struct DltTable {
    #[serde(default)]
    pub columns: UniqueMap<DltColumn>,
    #[serde(default)]
    pub write_disposition: Option<String>,
    #[serde(default)]
    pub table_format: Option<String>,
    #[serde(default)]
    pub resource: Option<String>,
    #[serde(rename = "x-normalizer", default)]
    pub normalizer: Option<Normalizer>,
}

/// dlt's normalizer hints on a table; `seen-data` is set once a table has
/// received rows (dlt's `has_table_seen_data`).
#[derive(Debug, Deserialize)]
pub struct Normalizer {
    #[serde(rename = "seen-data", default)]
    pub seen_data: Option<bool>,
}

impl DltTable {
    /// dlt's notion of a table that holds loaded data
    /// (`Schema.data_tables(seen_data_only=True)` in dlt 1.33.0): not one of
    /// dlt's own tables (prefix `_dlt` in the snake_case naming), at least one
    /// column with a data type, and rows seen by the normalizer.
    pub fn is_data_table(&self, name: &str) -> bool {
        !name.starts_with("_dlt")
            && self.columns.0.values().any(|c| c.data_type.is_some())
            && self
                .normalizer
                .as_ref()
                .is_some_and(|n| n.seen_data == Some(true))
    }
}

#[derive(Debug, Deserialize)]
pub struct DltColumn {
    #[serde(default)]
    pub name: Option<String>,
    #[serde(default)]
    pub data_type: Option<String>,
    #[serde(default)]
    pub nullable: Option<bool>,
}
