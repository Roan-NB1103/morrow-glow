//! dlt metadata extractor (ADR-0014): reads one run directory that the demo's
//! ingestion writes after a successful dlt load
//! (`<runs dir>/<pipeline>/<load id>/`, `demo/ingestion/ingest.py`), with the
//! run report `load.json` and dlt's schema as JSON, and returns:
//!
//! - a `dlt-pipeline` resource for the pipeline;
//! - a `writes` relation from it to each data table of dlt's schema after the
//!   load (not dlt's own `_dlt*` tables; only tables that have received rows),
//!   by locator, `unresolved`, with the table's columns;
//! - a `job-run` resource for the load and a `runs` relation from it to the
//!   pipeline, with status, times and, per table this load wrote, rows and
//!   source file.
//!
//! dlt's pickled run trace and its working directory are never read.

mod artifacts;

use artifacts::{
    DltSchema, REPORT, REPORT_FORMAT, REPORT_VERSIONS, Report, SCHEMA_ENGINE_VERSION,
    SNAPSHOT_RULE, TableSnapshots,
};
use morrow_glow_connector_sdk::{
    ArtifactDir, ArtifactSource, Attributes, ErrorCode, ExtractError, MAX_ARTIFACT_BYTES,
    Provenance, Records, Relation, RelationKind, Resource, TableLocator, Target, Timestamp,
};
use morrow_glow_metadata_core::{CanonicalKey, Component, DltPipelineKey, JobRunKey, RunId, Uuid};
use serde_json::{Value, json};
use std::collections::BTreeSet;
use std::path::Path;

pub use artifacts::REPORT as REPORT_FILE;

/// The one status a run report may carry: reports are written only after a
/// load succeeded.
const LOADED: &str = "loaded";

/// One dlt load's run directory, ready to be read.
pub struct DltRun {
    dir: ArtifactDir,
    environment: Component,
}

impl DltRun {
    /// `run_dir`: `<runs dir>/<pipeline>/<load id>`. `environment`: the
    /// deployment's environment name in canonical keys (`playground`).
    pub fn new(run_dir: &Path, environment: &str) -> Result<Self, ExtractError> {
        Ok(Self {
            environment: component(environment, None, "environment")?,
            dir: ArtifactDir::open(run_dir)?,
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
    ExtractError::new(ErrorCode::InvalidValue, Some(artifact), message)
}

fn inconsistent(artifact: &str, message: String) -> ExtractError {
    ExtractError::new(ErrorCode::Inconsistent, Some(artifact), message)
}

/// The longest pipeline or schema name `ingest.py` accepts (`NAME`,
/// `^[a-z][a-z0-9_]{0,62}$`); the two must stay equal (no reason for the
/// length is recorded there).
const MAX_NAME_CHARS: usize = 63;
/// A dlt load ID, `<seconds>.<fraction>`: up to 12 digits of seconds (they
/// reach past the year 30000) and a fraction up to nanoseconds.
const MAX_LOAD_ID_SECONDS_DIGITS: usize = 12;
const MAX_FRACTION_DIGITS: usize = 9;
/// `ingest.py`'s time format, and its whole-seconds part that `Timestamp`
/// parses.
const TIME_FORMAT: &str = "YYYY-MM-DDTHH:MM:SS.ffffffZ";
const SECONDS_PART: usize = "YYYY-MM-DDTHH:MM:SS".len();
/// A SHA-256 digest in hexadecimal: 32 bytes, two digits each.
const SHA256_HEX_CHARS: usize = 64;

/// A pipeline or schema name as `ingest.py` accepts it when it writes the
/// report. The schema name is also a file name.
fn check_name(field: &str, value: &str) -> Result<(), ExtractError> {
    let ok = (1..=MAX_NAME_CHARS).contains(&value.len())
        && value.as_bytes()[0].is_ascii_lowercase()
        && value
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_');
    if ok {
        Ok(())
    } else {
        Err(invalid(
            REPORT,
            format!("{field} {value:?} is not a name of lower-case letters, digits and _"),
        ))
    }
}

/// A dlt load ID: seconds and a fraction, as dlt writes it (`1765656000.123456`).
fn check_load_id(value: &str) -> Result<(), ExtractError> {
    let ok = value.split_once('.').is_some_and(|(s, f)| {
        (1..=MAX_LOAD_ID_SECONDS_DIGITS).contains(&s.len())
            && (1..=MAX_FRACTION_DIGITS).contains(&f.len())
            && s.bytes().chain(f.bytes()).all(|b| b.is_ascii_digit())
    });
    if ok {
        Ok(())
    } else {
        Err(invalid(
            REPORT,
            format!("load_id {value:?} is not a dlt load ID"),
        ))
    }
}

/// A time as `ingest.py` writes it: UTC with microseconds,
/// `YYYY-MM-DDTHH:MM:SS.ffffffZ`.
fn check_time(field: &str, value: &str) -> Result<(), ExtractError> {
    let bytes = value.as_bytes();
    let last = TIME_FORMAT.len() - 1;
    let ok = bytes.len() == TIME_FORMAT.len()
        && bytes[SECONDS_PART] == b'.'
        && bytes[SECONDS_PART + 1..last].iter().all(u8::is_ascii_digit)
        && bytes[last] == b'Z'
        && Timestamp::parse(&format!("{}Z", &value[..SECONDS_PART])).is_some();
    if ok {
        Ok(())
    } else {
        Err(invalid(
            REPORT,
            format!("{field} {value:?} is not {TIME_FORMAT}"),
        ))
    }
}

fn check_sha256(field: &str, value: &str) -> Result<(), ExtractError> {
    if value.len() == SHA256_HEX_CHARS
        && value
            .bytes()
            .all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
    {
        Ok(())
    } else {
        Err(invalid(
            REPORT,
            format!("{field} is not a lower-case SHA-256"),
        ))
    }
}

/// A UUID as PyIceberg prints a table's `table-uuid`: lower-case hex in the
/// 8-4-4-4-12 form.
fn check_uuid(field: &str, value: &str) -> Result<(), ExtractError> {
    if Uuid::parse_canonical(value).is_ok() {
        Ok(())
    } else {
        Err(invalid(REPORT, format!("{field} is not a lower-case UUID")))
    }
}

/// An Iceberg snapshot ID is non-negative (ADR-0007); `-1` means "no snapshot"
/// in table metadata and is written as `null` in the report.
fn check_snapshot_id(table: &str, what: &str, id: Option<i64>) -> Result<(), ExtractError> {
    match id {
        Some(id) if id < 0 => Err(invalid(
            REPORT,
            format!("table {table:?}: {what} {id} is not a snapshot ID"),
        )),
        _ => Ok(()),
    }
}

impl DltRun {
    fn check_report(report: &Report) -> Result<(), ExtractError> {
        if report.format != REPORT_FORMAT || !REPORT_VERSIONS.contains(&report.format_version) {
            return Err(ExtractError::new(
                ErrorCode::SchemaVersion,
                Some(REPORT),
                format!(
                    "format {:?} version {}; this extractor reads {REPORT_FORMAT:?} versions {REPORT_VERSIONS:?}",
                    report.format, report.format_version
                ),
            ));
        }
        if report.status != LOADED {
            return Err(invalid(
                REPORT,
                format!(
                    "status {:?}: a run report is written only for a load that succeeded",
                    report.status
                ),
            ));
        }
        check_name("pipeline", &report.pipeline)?;
        check_name("schema.name", &report.schema.name)?;
        check_load_id(&report.load_id)?;
        check_time("started_at", &report.started_at)?;
        check_time("finished_at", &report.finished_at)?;
        if report.finished_at < report.started_at {
            return Err(inconsistent(
                REPORT,
                "finished_at is before started_at".into(),
            ));
        }
        if report.schema.file != format!("{}.schema.json", report.schema.name) {
            return Err(invalid(
                REPORT,
                format!(
                    "schema file {:?} is not <schema name>.schema.json",
                    report.schema.file
                ),
            ));
        }
        check_sha256("batch.manifest_sha256", &report.batch.manifest_sha256)?;
        if report.tables.is_empty() {
            return Err(invalid(REPORT, "a load without tables".into()));
        }
        let mut names = BTreeSet::new();
        for table in &report.tables {
            component(&table.name, Some(REPORT), "table name")?;
            check_sha256("tables[].source_sha256", &table.source_sha256)?;
            if !names.insert(table.name.as_str()) {
                return Err(inconsistent(
                    REPORT,
                    format!("table {:?} is listed twice", table.name),
                ));
            }
            match (report.format_version, &table.snapshots) {
                (1, None) => {}
                (1, Some(_)) => {
                    return Err(invalid(
                        REPORT,
                        format!("table {:?}: snapshots in a version 1 report", table.name),
                    ));
                }
                (_, None) => {
                    return Err(invalid(
                        REPORT,
                        format!("table {:?}: no snapshots", table.name),
                    ));
                }
                (_, Some(snapshots)) => check_snapshots(&table.name, table.rows, snapshots)?,
            }
        }
        Ok(())
    }
}

/// Iceberg's snapshot operations.
const OPERATIONS: [&str; 4] = ["append", "replace", "overwrite", "delete"];

/// A table's snapshots in a version 2 report (ADR-0015 decision 3): the rule,
/// a confidence that follows from the chain, a chain whose links hold, and an
/// `exact` snapshot that added the load's rows.
fn check_snapshots(table: &str, rows: u64, s: &TableSnapshots) -> Result<(), ExtractError> {
    let bad = |message: &str| inconsistent(REPORT, format!("table {table:?}: {message}"));
    if s.rule != SNAPSHOT_RULE {
        return Err(invalid(
            REPORT,
            format!(
                "table {table:?}: snapshot rule {:?}, expected {SNAPSHOT_RULE:?}",
                s.rule
            ),
        ));
    }
    let expected = match (s.chain_complete, s.new.len()) {
        (false, _) | (true, 2..) => "ambiguous",
        (true, 1) => "exact",
        (true, 0) => "none",
    };
    if s.confidence != expected {
        return Err(bad(&format!(
            "confidence {:?}, but the chain gives {expected:?}",
            s.confidence
        )));
    }
    if let Some(uuid) = &s.table_uuid {
        check_uuid("tables[].snapshots.table_uuid", uuid)?;
    }
    if s.after.is_some() && s.table_uuid.is_none() {
        return Err(bad("a current snapshot without a table UUID"));
    }
    check_snapshot_id(table, "before", s.before)?;
    check_snapshot_id(table, "after", s.after)?;
    let mut seen = BTreeSet::new();
    for (i, snapshot) in s.new.iter().enumerate() {
        check_snapshot_id(table, "snapshot_id", Some(snapshot.snapshot_id))?;
        check_snapshot_id(table, "parent_snapshot_id", snapshot.parent_snapshot_id)?;
        check_time(
            "tables[].snapshots.new[].committed_at",
            &snapshot.committed_at,
        )?;
        if !seen.insert(snapshot.snapshot_id) {
            return Err(bad("a snapshot is listed twice"));
        }
        if i > 0 && snapshot.parent_snapshot_id != Some(s.new[i - 1].snapshot_id) {
            return Err(bad("the new snapshots do not form a chain"));
        }
        if let Some(op) = &snapshot.operation
            && !OPERATIONS.contains(&op.as_str())
        {
            return Err(invalid(
                REPORT,
                format!("table {table:?}: snapshot operation {op:?}"),
            ));
        }
    }
    if let [only] = s.new.as_slice()
        && s.chain_complete
        && only.added_records.is_some_and(|added| added != rows)
    {
        return Err(bad(
            "the load's snapshot added another number of rows than the load",
        ));
    }
    match (s.new.first(), s.new.last()) {
        (Some(first), Some(last)) => {
            if Some(last.snapshot_id) != s.after {
                return Err(bad("the newest new snapshot is not the current one"));
            }
            if s.chain_complete && first.parent_snapshot_id != s.before {
                return Err(bad(
                    "the oldest new snapshot does not follow the earlier current one",
                ));
            }
        }
        _ => {
            if s.chain_complete && s.after != s.before {
                return Err(bad("no new snapshot, but the current snapshot changed"));
            }
        }
    }
    Ok(())
}

/// A table's checked snapshots as they go into the `runs` relation: the
/// report's fields, unchanged.
fn snapshots_value(s: &TableSnapshots) -> Value {
    let new: Vec<Value> = s
        .new
        .iter()
        .map(|n| {
            json!({
                "snapshot_id": n.snapshot_id,
                "parent_snapshot_id": n.parent_snapshot_id,
                "committed_at": n.committed_at,
                "operation": n.operation,
                "added_records": n.added_records,
            })
        })
        .collect();
    json!({
        "rule": s.rule,
        "table_uuid": s.table_uuid,
        "before": s.before,
        "after": s.after,
        "chain_complete": s.chain_complete,
        "confidence": s.confidence,
        "new": new,
    })
}

impl ArtifactSource for DltRun {
    fn extract(&self, read_at: Timestamp) -> Result<Records, ExtractError> {
        let report_file = self.dir.read(REPORT, MAX_ARTIFACT_BYTES)?;
        let report: Report = report_file.parse_json()?;
        Self::check_report(&report)?;
        let pipeline = component(&report.pipeline, Some(REPORT), "pipeline")?;
        let load_id = component(&report.load_id, Some(REPORT), "load_id")?;
        let catalog = component(&report.destination.catalog, Some(REPORT), "catalog")?;
        let dataset = component(&report.destination.dataset, Some(REPORT), "dataset")?;

        let schema_file = self.dir.read(&report.schema.file, MAX_ARTIFACT_BYTES)?;
        let schema: DltSchema = schema_file.parse_json()?;
        let schema_name = schema_file.name.as_str();
        if schema.engine_version != SCHEMA_ENGINE_VERSION {
            return Err(ExtractError::new(
                ErrorCode::SchemaVersion,
                Some(schema_name),
                format!(
                    "engine_version {}; this extractor reads {SCHEMA_ENGINE_VERSION}",
                    schema.engine_version
                ),
            ));
        }
        if schema.name != report.schema.name || schema.version_hash != report.schema.version_hash {
            return Err(inconsistent(
                schema_name,
                format!(
                    "schema {:?} version {:?}, but {REPORT} names {:?} version {:?}",
                    schema.name,
                    schema.version_hash,
                    report.schema.name,
                    report.schema.version_hash
                ),
            ));
        }

        let report_prov = Provenance {
            artifact: REPORT.into(),
            sha256: report_file.sha256.clone(),
            schema_version: Some(format!("{REPORT_FORMAT}/v{}", report.format_version)),
            tool: Some("dlt".into()),
            tool_version: Some(report.dlt_version.clone()),
            read_at,
        };
        let schema_prov = Provenance {
            artifact: schema_file.name.clone(),
            sha256: schema_file.sha256.clone(),
            schema_version: Some(format!("dlt-schema-engine/v{}", schema.engine_version)),
            tool: Some("dlt".into()),
            tool_version: Some(report.dlt_version.clone()),
            read_at,
        };

        let pipeline_key = CanonicalKey::DltPipeline(DltPipelineKey {
            environment: self.environment.clone(),
            pipeline: pipeline.clone(),
        });
        let run_key = CanonicalKey::JobRun(JobRunKey {
            environment: self.environment.clone(),
            run: RunId::Dlt { pipeline, load_id },
        });
        let destination = json!({
            "type": report.destination.kind,
            "table_format": report.destination.table_format,
            "catalog": report.destination.catalog,
            "dataset": report.destination.dataset,
        });

        let mut records = Records::default();
        let mut a = Attributes::new();
        a.insert("pipeline".into(), json!(report.pipeline));
        a.insert("destination".into(), destination.clone());
        a.insert("schema_name".into(), json!(report.schema.name));
        records.resources.push(Resource {
            key: pipeline_key.clone(),
            attributes: a,
            provenance: vec![report_prov.clone()],
        });

        // What this load wrote, for the `runs` relation: each table must be a
        // data table of the schema after the load.
        let mut loaded = Vec::new();
        for table in &report.tables {
            let known = schema.tables.0.get(&table.name);
            if !known.is_some_and(|t| t.is_data_table(&table.name)) {
                return Err(inconsistent(
                    schema_name,
                    format!(
                        "table {:?} of {REPORT} is not a data table of the schema",
                        table.name
                    ),
                ));
            }
            let mut entry = json!({
                "name": table.name,
                "rows": table.rows,
                "source_file": table.source_file,
                "source_sha256": table.source_sha256,
            });
            // Version 2: the checked snapshots, as the linker's input (ADR-0015
            // decision 7); version 1 gives the same bytes as before.
            if let Some(s) = &table.snapshots {
                entry["snapshots"] = snapshots_value(s);
            }
            loaded.push(entry);
        }

        // The pipeline writes every data table of its schema, whichever of
        // them this load touched (as a dbt model materializes its table
        // whatever ran).
        for (table, dlt_table) in &schema.tables.0 {
            if !dlt_table.is_data_table(table) {
                continue;
            }
            component(table, Some(schema_name), "table name")?;
            let mut columns = Vec::new();
            for (name, column) in &dlt_table.columns.0 {
                if column.name.as_deref().is_some_and(|n| n != name) {
                    return Err(inconsistent(
                        schema_name,
                        format!("column {name:?} of {table:?} has another name"),
                    ));
                }
                let mut c = serde_json::Map::new();
                c.insert("name".into(), json!(name));
                if let Some(t) = &column.data_type {
                    c.insert("data_type".into(), json!(t));
                }
                if let Some(n) = column.nullable {
                    c.insert("nullable".into(), json!(n));
                }
                columns.push(Value::Object(c));
            }
            let mut a = Attributes::new();
            a.insert("columns".into(), Value::Array(columns));
            for (name, value) in [
                ("write_disposition", &dlt_table.write_disposition),
                ("table_format", &dlt_table.table_format),
                ("resource", &dlt_table.resource),
            ] {
                if let Some(v) = value {
                    a.insert(name.into(), json!(v));
                }
            }
            records.relations.push(Relation {
                kind: RelationKind::Writes,
                from: pipeline_key.clone(),
                to: Target::Table(TableLocator {
                    catalog: Some(catalog.as_str().to_owned()),
                    namespace: vec![dataset.as_str().to_owned()],
                    name: table.clone(),
                }),
                attributes: a,
                provenance: vec![report_prov.clone(), schema_prov.clone()],
            });
        }

        let mut a = Attributes::new();
        a.insert("system".into(), json!("dlt"));
        a.insert("pipeline".into(), json!(report.pipeline));
        a.insert("load_id".into(), json!(report.load_id));
        a.insert("outcome".into(), json!("success"));
        a.insert("started_at".into(), json!(report.started_at));
        a.insert("finished_at".into(), json!(report.finished_at));
        a.insert("dlt_version".into(), json!(report.dlt_version));
        a.insert(
            "schema_version_hash".into(),
            json!(report.schema.version_hash),
        );
        a.insert(
            "batch".into(),
            json!({"date": report.batch.date, "manifest_sha256": report.batch.manifest_sha256}),
        );
        records.resources.push(Resource {
            key: run_key.clone(),
            attributes: a,
            provenance: vec![report_prov.clone()],
        });

        let mut a = Attributes::new();
        a.insert("status".into(), json!(report.status));
        a.insert("started_at".into(), json!(report.started_at));
        a.insert("finished_at".into(), json!(report.finished_at));
        a.insert("tables".into(), Value::Array(loaded));
        records.relations.push(Relation {
            kind: RelationKind::Runs,
            from: run_key,
            to: Target::Resource(pipeline_key),
            attributes: a,
            provenance: vec![report_prov],
        });
        Ok(records)
    }
}
