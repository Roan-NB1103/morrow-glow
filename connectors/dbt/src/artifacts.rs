//! The parts of dbt's `manifest.json` (schema v12) and `run_results.json`
//! (schema v6) that the extractor reads. Other fields are ignored, so a dbt
//! release that adds fields still parses; the schema version is checked.

use morrow_glow_connector_sdk::UniqueMap;
use serde::Deserialize;

pub const MANIFEST_SCHEMA: &str = "https://schemas.getdbt.com/dbt/manifest/v12.json";
pub const RUN_RESULTS_SCHEMA: &str = "https://schemas.getdbt.com/dbt/run-results/v6.json";

#[derive(Debug, Deserialize)]
pub struct Manifest {
    pub metadata: ManifestMetadata,
    pub nodes: UniqueMap<Node>,
    pub sources: UniqueMap<Source>,
    #[serde(default)]
    pub unit_tests: UniqueMap<UnitTest>,
}

#[derive(Debug, Deserialize)]
pub struct ManifestMetadata {
    pub dbt_schema_version: String,
    pub dbt_version: String,
    pub invocation_id: String,
    pub project_name: String,
}

#[derive(Debug, Deserialize)]
pub struct Node {
    pub unique_id: String,
    pub resource_type: String,
    pub name: String,
    pub package_name: String,
    #[serde(default)]
    pub database: Option<String>,
    #[serde(default)]
    pub schema: Option<String>,
    #[serde(default)]
    pub alias: Option<String>,
    #[serde(default)]
    pub relation_name: Option<String>,
    #[serde(default)]
    pub original_file_path: Option<String>,
    #[serde(default)]
    pub fqn: Vec<String>,
    #[serde(default)]
    pub checksum: Option<Checksum>,
    #[serde(default)]
    pub config: NodeConfig,
    #[serde(default)]
    pub depends_on: DependsOn,
    /// The node a generic test is attached to (tests only).
    #[serde(default)]
    pub attached_node: Option<String>,
    /// The columns declared in the project's YAML, by name; only the names are read.
    #[serde(default)]
    pub columns: std::collections::BTreeMap<String, serde::de::IgnoredAny>,
}

#[derive(Debug, Default, Deserialize)]
pub struct NodeConfig {
    #[serde(default)]
    pub materialized: Option<String>,
}

#[derive(Debug, Default, Deserialize)]
pub struct DependsOn {
    #[serde(default)]
    pub nodes: Vec<String>,
}

#[derive(Debug, Deserialize)]
pub struct Checksum {
    pub name: String,
    pub checksum: String,
}

#[derive(Debug, Deserialize)]
pub struct Source {
    pub unique_id: String,
    pub name: String,
    pub source_name: String,
    pub package_name: String,
    #[serde(default)]
    pub database: Option<String>,
    pub schema: String,
    pub identifier: String,
    #[serde(default)]
    pub relation_name: Option<String>,
    #[serde(default)]
    pub loader: Option<String>,
    #[serde(default)]
    pub original_file_path: Option<String>,
    #[serde(default)]
    pub fqn: Vec<String>,
}

#[derive(Debug, Deserialize)]
pub struct UnitTest {
    pub unique_id: String,
    #[serde(default)]
    pub tested_node_unique_id: Option<String>,
}

#[derive(Debug, Deserialize)]
pub struct RunResults {
    pub metadata: RunResultsMetadata,
    pub results: Vec<RunResult>,
    #[serde(default)]
    pub elapsed_time: Option<f64>,
    #[serde(default)]
    pub args: Option<RunArgs>,
}

#[derive(Debug, Deserialize)]
pub struct RunResultsMetadata {
    pub dbt_schema_version: String,
    pub dbt_version: String,
    pub invocation_id: String,
    #[serde(default)]
    pub generated_at: Option<String>,
}

#[derive(Debug, Deserialize)]
pub struct RunArgs {
    #[serde(default)]
    pub which: Option<String>,
}

#[derive(Debug, Deserialize)]
pub struct RunResult {
    pub unique_id: String,
    pub status: String,
    #[serde(default)]
    pub timing: Vec<Timing>,
    #[serde(default)]
    pub execution_time: Option<f64>,
    #[serde(default)]
    pub failures: Option<u64>,
}

#[derive(Debug, Deserialize)]
pub struct Timing {
    /// The phase: `compile` or `execute`.
    pub name: String,
    #[serde(default)]
    pub started_at: Option<String>,
    #[serde(default)]
    pub completed_at: Option<String>,
}
