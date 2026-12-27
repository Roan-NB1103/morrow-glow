//! dbt metadata extractor (ADR-0014): reads the target directory of one dbt
//! invocation (`manifest.json`, and `run_results.json` if the invocation ran
//! anything) and the project's `catalogs.yml`, and returns:
//!
//! - a `dbt-model` resource for each model, seed, snapshot and source;
//! - `depends_on` relations between them, as the manifest declares;
//! - `materializes` (models, seeds, snapshots) and `refers_to` (sources)
//!   relations to their tables, by locator, `unresolved`;
//! - a `job-run` resource for the invocation and a `runs` relation to each
//!   node that it ran or tested, with statuses, timings (each phase as dbt
//!   records it, for ADR-0015's `execute` window) and test results.
//!
//! dbt's `message` texts are not copied: error and test-failure messages can
//! contain data values.

mod artifacts;
mod catalogs;

pub use catalogs::CatalogMap;

use artifacts::{MANIFEST_SCHEMA, Manifest, Node, RUN_RESULTS_SCHEMA, RunResult, RunResults};
use morrow_glow_connector_sdk::{
    ArtifactDir, ArtifactSource, Attributes, ErrorCode, ExtractError, MAX_ARTIFACT_BYTES,
    Provenance, Records, Relation, RelationKind, Resource, TableLocator, Target, Timestamp,
};
use morrow_glow_metadata_core::{CanonicalKey, Component, DbtModelKey, JobRunKey, RunId};
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::path::Path;

/// Node types that are resources of the dbt graph (sources come from the
/// manifest's `sources`).
const GRAPH_NODE_TYPES: [&str; 3] = ["model", "seed", "snapshot"];
/// Result statuses that make an invocation's outcome `error`.
const FAILED_STATUSES: [&str; 3] = ["error", "fail", "runtime error"];

pub const MANIFEST: &str = "manifest.json";
pub const RUN_RESULTS: &str = "run_results.json";

/// One dbt invocation's artifacts, ready to be read.
pub struct DbtArtifacts {
    dir: ArtifactDir,
    catalogs: CatalogMap,
    environment: Component,
}

impl DbtArtifacts {
    /// `target_dir`: the invocation's target directory. `catalogs`: the dbt
    /// project's `catalogs.yml`, read already. `environment`: the
    /// deployment's environment name in canonical keys (`playground`).
    pub fn new(
        target_dir: &Path,
        catalogs: CatalogMap,
        environment: &str,
    ) -> Result<Self, ExtractError> {
        let environment = component(environment, None, "environment")?;
        Ok(Self {
            dir: ArtifactDir::open(target_dir)?,
            catalogs,
            environment,
        })
    }
}

fn component(value: &str, artifact: Option<&str>, what: &str) -> Result<Component, ExtractError> {
    Component::new(value).map_err(|e| {
        ExtractError::new(
            ErrorCode::InvalidValue,
            artifact,
            format!("{what} {value:?}: {e}"),
        )
    })
}

fn invalid(artifact: &str, message: String) -> ExtractError {
    ExtractError::new(ErrorCode::Inconsistent, Some(artifact), message)
}

/// dbt's phases in `timing`.
const PHASES: [&str; 2] = ["compile", "execute"];

/// A time as `run_results.json` writes it, `YYYY-MM-DDTHH:MM:SS[.fraction]Z`
/// with up to 9 fraction digits, as (seconds, nanoseconds) for comparing:
/// dbt Core writes 6 digits and dbt-oss 9, so the text alone does not sort.
/// The longest fraction of a second accepted in a time: nanoseconds (dbt
/// writes microseconds).
const MAX_FRACTION_DIGITS: usize = 9;
/// The two artifacts a record comes from: `manifest.json` and, for a table,
/// the catalog map, or for a run, `run_results.json`.
type SourcePair = [Provenance; 2];

fn parse_time(field: &str, value: &str) -> Result<(i64, u32), ExtractError> {
    let bad = || {
        ExtractError::new(
            ErrorCode::InvalidValue,
            Some(RUN_RESULTS),
            format!("{field} {value:?} is not YYYY-MM-DDTHH:MM:SS[.fraction]Z"),
        )
    };
    let body = value.strip_suffix('Z').ok_or_else(bad)?;
    let (whole, fraction) = body.split_once('.').unwrap_or((body, ""));
    if body.contains('.')
        && (fraction.is_empty()
            || fraction.len() > MAX_FRACTION_DIGITS
            || !fraction.bytes().all(|b| b.is_ascii_digit()))
    {
        return Err(bad());
    }
    let seconds = Timestamp::parse(&format!("{whole}Z"))
        .ok_or_else(bad)?
        .unix_seconds();
    let nanos = format!("{fraction:0<9}")
        .parse::<u32>()
        .map_err(|_| bad())?;
    Ok((seconds, nanos))
}

/// One result's timing: each phase as dbt records it (in dbt's order), and
/// the earliest start and latest end over the phases.
struct ResultTiming {
    phases: Vec<Value>,
    started: Option<String>,
    completed: Option<String>,
}

/// Phases are `compile` and `execute`, each at most once, and none ends
/// before it starts.
fn timing(r: &RunResult) -> Result<ResultTiming, ExtractError> {
    let mut phases = Vec::new();
    let mut seen = Vec::new();
    let mut started: Option<((i64, u32), &str)> = None;
    let mut completed: Option<((i64, u32), &str)> = None;
    for t in &r.timing {
        if !PHASES.contains(&t.name.as_str()) || seen.contains(&t.name.as_str()) {
            return Err(ExtractError::new(
                ErrorCode::InvalidValue,
                Some(RUN_RESULTS),
                format!("result for {:?}: timing phase {:?}", r.unique_id, t.name),
            ));
        }
        seen.push(t.name.as_str());
        let start = match &t.started_at {
            Some(s) => Some((parse_time("timing[].started_at", s)?, s.as_str())),
            None => None,
        };
        let end = match &t.completed_at {
            Some(c) => Some((parse_time("timing[].completed_at", c)?, c.as_str())),
            None => None,
        };
        if let (Some((s, _)), Some((c, _))) = (start, end)
            && c < s
        {
            return Err(invalid(
                RUN_RESULTS,
                format!(
                    "result for {:?}: phase {:?} ends before it starts",
                    r.unique_id, t.name
                ),
            ));
        }
        if let Some(s) = start
            && started.is_none_or(|e| s.0 < e.0)
        {
            started = Some(s);
        }
        if let Some(c) = end
            && completed.is_none_or(|e| c.0 > e.0)
        {
            completed = Some(c);
        }
        let mut phase = serde_json::Map::new();
        phase.insert("name".into(), json!(t.name));
        if let Some(s) = &t.started_at {
            phase.insert("started_at".into(), json!(s));
        }
        if let Some(c) = &t.completed_at {
            phase.insert("completed_at".into(), json!(c));
        }
        phases.push(Value::Object(phase));
    }
    Ok(ResultTiming {
        phases,
        started: started.map(|s| s.1.to_owned()),
        completed: completed.map(|c| c.1.to_owned()),
    })
}

impl ArtifactSource for DbtArtifacts {
    fn extract(&self, read_at: Timestamp) -> Result<Records, ExtractError> {
        let manifest_file = self.dir.read(MANIFEST, MAX_ARTIFACT_BYTES)?;
        let manifest: Manifest = manifest_file.parse_json()?;
        let meta = &manifest.metadata;
        if meta.dbt_schema_version != MANIFEST_SCHEMA {
            return Err(ExtractError::new(
                ErrorCode::SchemaVersion,
                Some(MANIFEST),
                format!(
                    "schema {:?}; this extractor reads {MANIFEST_SCHEMA:?}",
                    meta.dbt_schema_version
                ),
            ));
        }
        let run_file = self.dir.read_optional(RUN_RESULTS, MAX_ARTIFACT_BYTES)?;
        let run: Option<RunResults> = match &run_file {
            Some(f) => Some(f.parse_json()?),
            None => None,
        };
        if let Some(run) = &run {
            if run.metadata.dbt_schema_version != RUN_RESULTS_SCHEMA {
                return Err(ExtractError::new(
                    ErrorCode::SchemaVersion,
                    Some(RUN_RESULTS),
                    format!(
                        "schema {:?}; this extractor reads {RUN_RESULTS_SCHEMA:?}",
                        run.metadata.dbt_schema_version
                    ),
                ));
            }
            if run.metadata.invocation_id != meta.invocation_id {
                return Err(invalid(
                    RUN_RESULTS,
                    format!(
                        "invocation {:?}, but {MANIFEST} is of invocation {:?}",
                        run.metadata.invocation_id, meta.invocation_id
                    ),
                ));
            }
        }

        let manifest_prov = Provenance {
            artifact: MANIFEST.into(),
            sha256: manifest_file.sha256.clone(),
            schema_version: Some(meta.dbt_schema_version.clone()),
            tool: Some("dbt".into()),
            tool_version: Some(meta.dbt_version.clone()),
            read_at,
        };
        let catalogs_prov = self.catalogs.provenance(read_at);
        let project = component(&meta.project_name, Some(MANIFEST), "project name")?;
        let key = |unique_id: &str| -> Result<CanonicalKey, ExtractError> {
            Ok(CanonicalKey::DbtModel(DbtModelKey {
                environment: self.environment.clone(),
                project: project.clone(),
                unique_id: component(unique_id, Some(MANIFEST), "unique_id")?,
            }))
        };

        let mut records = Records::default();
        // The graph: models, seeds and snapshots, then sources.
        let graph: BTreeMap<&str, &Node> = manifest
            .nodes
            .0
            .iter()
            .filter(|(_, n)| GRAPH_NODE_TYPES.contains(&n.resource_type.as_str()))
            .map(|(id, n)| (id.as_str(), n))
            .collect();
        for (id, node) in &manifest.nodes.0 {
            if *id != node.unique_id {
                return Err(invalid(
                    MANIFEST,
                    format!("nodes: key {id:?} holds unique_id {:?}", node.unique_id),
                ));
            }
        }
        for (id, source) in &manifest.sources.0 {
            if *id != source.unique_id || manifest.nodes.0.contains_key(id) {
                return Err(invalid(
                    MANIFEST,
                    format!("sources: key {id:?} is not a unique source ID"),
                ));
            }
        }
        let in_graph = |id: &str| graph.contains_key(id) || manifest.sources.0.contains_key(id);

        for (&id, node) in &graph {
            let from = key(id)?;
            let mut a = Attributes::new();
            a.insert("resource_type".into(), json!(node.resource_type));
            a.insert("name".into(), json!(node.name));
            a.insert("package_name".into(), json!(node.package_name));
            a.insert("fqn".into(), json!(node.fqn));
            put(&mut a, "original_file_path", &node.original_file_path);
            put(&mut a, "database", &node.database);
            put(&mut a, "schema", &node.schema);
            put(&mut a, "alias", &node.alias);
            put(&mut a, "relation_name", &node.relation_name);
            put(&mut a, "materialized", &node.config.materialized);
            if !node.columns.is_empty() {
                // Declared (documented) columns, sorted: what the project says
                // the table has, not a reading of the table itself.
                a.insert(
                    "columns".into(),
                    json!(node.columns.keys().collect::<Vec<_>>()),
                );
            }
            if let Some(c) = &node.checksum {
                a.insert(
                    "checksum".into(),
                    json!({"name": c.name, "checksum": c.checksum}),
                );
            }
            records.resources.push(Resource {
                key: from.clone(),
                attributes: a,
                provenance: vec![manifest_prov.clone()],
            });
            for dep in &node.depends_on.nodes {
                if !in_graph(dep) {
                    if manifest.nodes.0.contains_key(dep) {
                        continue; // not a graph node (for example an analysis)
                    }
                    return Err(invalid(
                        MANIFEST,
                        format!("{id:?} depends on {dep:?}, which the manifest does not list"),
                    ));
                }
                records.relations.push(Relation {
                    kind: RelationKind::DependsOn,
                    from: from.clone(),
                    to: Target::Resource(key(dep)?),
                    attributes: Attributes::new(),
                    provenance: vec![manifest_prov.clone()],
                });
            }
            let materialized = node.config.materialized.as_deref();
            if let (Some(schema), Some(alias)) = (&node.schema, &node.alias)
                && materialized != Some("ephemeral")
            {
                records.relations.push(self.table_relation(
                    RelationKind::Materializes,
                    from,
                    node.database.as_deref(),
                    schema,
                    alias,
                    materialized,
                    [manifest_prov.clone(), catalogs_prov.clone()],
                ));
            }
        }
        for (id, source) in &manifest.sources.0 {
            let from = key(id)?;
            let mut a = Attributes::new();
            a.insert("resource_type".into(), json!("source"));
            a.insert("name".into(), json!(source.name));
            a.insert("source_name".into(), json!(source.source_name));
            a.insert("package_name".into(), json!(source.package_name));
            a.insert("fqn".into(), json!(source.fqn));
            a.insert("schema".into(), json!(source.schema));
            a.insert("identifier".into(), json!(source.identifier));
            put(&mut a, "original_file_path", &source.original_file_path);
            put(&mut a, "database", &source.database);
            put(&mut a, "relation_name", &source.relation_name);
            put(
                &mut a,
                "loader",
                &source.loader.clone().filter(|l| !l.is_empty()),
            );
            records.resources.push(Resource {
                key: from.clone(),
                attributes: a,
                provenance: vec![manifest_prov.clone()],
            });
            records.relations.push(self.table_relation(
                RelationKind::RefersTo,
                from,
                source.database.as_deref(),
                &source.schema,
                &source.identifier,
                None,
                [manifest_prov.clone(), catalogs_prov.clone()],
            ));
        }

        if let (Some(run), Some(run_file)) = (&run, &run_file) {
            let run_prov = Provenance {
                artifact: RUN_RESULTS.into(),
                sha256: run_file.sha256.clone(),
                schema_version: Some(run.metadata.dbt_schema_version.clone()),
                tool: Some("dbt".into()),
                tool_version: Some(run.metadata.dbt_version.clone()),
                read_at,
            };
            self.run_records(
                &manifest,
                run,
                &graph,
                &key,
                [run_prov, manifest_prov],
                &mut records,
            )?;
        }
        Ok(records)
    }
}

/// Inserts `value` under `name` if it is present.
fn put(a: &mut Attributes, name: &str, value: &Option<String>) {
    if let Some(v) = value {
        a.insert(name.into(), json!(v));
    }
}

/// What one invocation did to one node: its own result, if it ran, and the
/// results of the tests attached to it.
#[derive(Default)]
struct NodeRun {
    result: Option<Attributes>,
    tests: Vec<Value>,
}

impl DbtArtifacts {
    #[allow(clippy::too_many_arguments)]
    fn table_relation(
        &self,
        kind: RelationKind,
        from: CanonicalKey,
        dbt_database: Option<&str>,
        schema: &str,
        name: &str,
        materialized: Option<&str>,
        provenance: SourcePair,
    ) -> Relation {
        let mut a = Attributes::new();
        if let Some(db) = dbt_database {
            a.insert("dbt_database".into(), json!(db));
        }
        if let Some(m) = materialized {
            a.insert("materialized".into(), json!(m));
        }
        Relation {
            kind,
            from,
            to: Target::Table(TableLocator {
                catalog: dbt_database
                    .and_then(|db| self.catalogs.catalog_of(db))
                    .map(str::to_owned),
                namespace: vec![schema.to_owned()],
                name: name.to_owned(),
            }),
            attributes: a,
            provenance: provenance.to_vec(),
        }
    }

    fn run_records(
        &self,
        manifest: &Manifest,
        run: &RunResults,
        graph: &BTreeMap<&str, &Node>,
        key: &dyn Fn(&str) -> Result<CanonicalKey, ExtractError>,
        provenance: SourcePair,
        records: &mut Records,
    ) -> Result<(), ExtractError> {
        let job = CanonicalKey::JobRun(JobRunKey {
            environment: self.environment.clone(),
            run: RunId::Dbt(component(
                &run.metadata.invocation_id,
                Some(RUN_RESULTS),
                "invocation_id",
            )?),
        });
        let mut per_node: BTreeMap<String, NodeRun> = BTreeMap::new();
        let mut unattached: Vec<Value> = Vec::new();
        let mut counts: BTreeMap<String, BTreeMap<String, u64>> = BTreeMap::new();
        let mut outcome = "success";
        for r in &run.results {
            let kind = r.unique_id.split('.').next().unwrap_or_default().to_owned();
            *counts
                .entry(kind.clone())
                .or_default()
                .entry(r.status.clone())
                .or_default() += 1;
            if FAILED_STATUSES.contains(&r.status.as_str()) {
                outcome = "error";
            }
            let ResultTiming {
                phases,
                started,
                completed,
            } = timing(r)?;
            let missing = || {
                invalid(
                    RUN_RESULTS,
                    format!(
                        "result for {:?}, which {MANIFEST} does not list",
                        r.unique_id
                    ),
                )
            };
            if graph.contains_key(r.unique_id.as_str()) {
                let mut a = Attributes::new();
                a.insert("status".into(), json!(r.status));
                if let Some(s) = started {
                    a.insert("started_at".into(), json!(s));
                }
                if let Some(c) = &completed {
                    a.insert("completed_at".into(), json!(c));
                }
                if let Some(t) = r.execution_time {
                    a.insert("execution_time".into(), json!(t));
                }
                // Each phase as dbt records it: ADR-0015 decision 4 takes the
                // `execute` window, not the span of all phases.
                a.insert("timing".into(), Value::Array(phases));
                per_node.entry(r.unique_id.clone()).or_default().result = Some(a);
                continue;
            }
            let tested = match kind.as_str() {
                "test" => {
                    let node = manifest.nodes.0.get(&r.unique_id).ok_or_else(missing)?;
                    node.attached_node
                        .clone()
                        .or_else(|| match &node.depends_on.nodes[..] {
                            [only] => Some(only.clone()),
                            _ => None,
                        })
                }
                "unit_test" => {
                    let unit = manifest
                        .unit_tests
                        .0
                        .get(&r.unique_id)
                        .ok_or_else(missing)?;
                    if unit.unique_id != r.unique_id {
                        return Err(missing());
                    }
                    unit.tested_node_unique_id.clone()
                }
                _ => {
                    // Other result kinds (for example operations) are only counted.
                    if !manifest.nodes.0.contains_key(&r.unique_id) {
                        return Err(missing());
                    }
                    continue;
                }
            };
            let mut t = serde_json::Map::new();
            t.insert("unique_id".into(), json!(r.unique_id));
            t.insert("status".into(), json!(r.status));
            if let Some(f) = r.failures {
                t.insert("failures".into(), json!(f));
            }
            if let Some(s) = started {
                t.insert("started_at".into(), json!(s));
            }
            if let Some(c) = completed {
                t.insert("completed_at".into(), json!(c));
            }
            match tested
                .filter(|id| graph.contains_key(id.as_str()) || manifest.sources.0.contains_key(id))
            {
                Some(id) => per_node.entry(id).or_default().tests.push(Value::Object(t)),
                None => unattached.push(Value::Object(t)),
            }
        }

        let mut a = Attributes::new();
        a.insert("system".into(), json!("dbt"));
        a.insert("invocation_id".into(), json!(run.metadata.invocation_id));
        a.insert("project".into(), json!(manifest.metadata.project_name));
        a.insert("outcome".into(), json!(outcome));
        a.insert("results".into(), json!(counts));
        if let Some(which) = run.args.as_ref().and_then(|a| a.which.as_ref()) {
            a.insert("command".into(), json!(which));
        }
        if let Some(g) = &run.metadata.generated_at {
            a.insert("generated_at".into(), json!(g));
        }
        if let Some(e) = run.elapsed_time {
            a.insert("elapsed_time".into(), json!(e));
        }
        if !unattached.is_empty() {
            unattached.sort_by(|x, y| x["unique_id"].as_str().cmp(&y["unique_id"].as_str()));
            a.insert("unattached_tests".into(), Value::Array(unattached));
        }
        records.resources.push(Resource {
            key: job.clone(),
            attributes: a,
            provenance: provenance.to_vec(),
        });
        for (id, node_run) in per_node {
            let mut a = node_run.result.unwrap_or_default();
            let mut tests = node_run.tests;
            tests.sort_by(|x, y| x["unique_id"].as_str().cmp(&y["unique_id"].as_str()));
            a.insert("tests".into(), Value::Array(tests));
            records.relations.push(Relation {
                kind: RelationKind::Runs,
                from: job.clone(),
                to: Target::Resource(key(&id)?),
                attributes: a,
                provenance: provenance.to_vec(),
            });
        }
        Ok(())
    }
}
