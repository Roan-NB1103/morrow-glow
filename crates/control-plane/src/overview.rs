//! `GET /api/v1/overview`: the state of the platform at a glance, from the
//! snapshot's records only (no query on the data itself).

use crate::store::{Run, Snapshot, Sources};
use serde_json::{Map, Value, json};
use std::collections::{BTreeMap, BTreeSet};

/// The medallion layers, in order; a table's layer is its schema (namespace).
pub const LAYERS: [&str; 3] = ["bronze", "silver", "gold"];

pub fn overview(sources: &Sources, snapshot: &Snapshot) -> Value {
    let mut tables: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    if let Some(run) = snapshot.dbt_runs.first() {
        for model in records(run, "resource", "dbt-model") {
            let a = &model["attributes"]; // a dbt node's table name: its alias, else its name
            let name = str_at(a, "alias").or_else(|| str_at(a, "name"));
            if let (Some(schema), Some(name)) = (str_at(a, "schema"), name) {
                tables
                    .entry(schema.to_owned())
                    .or_default()
                    .insert(name.to_owned());
            }
        }
    }
    for relation in snapshot.dlt_loads.iter().flat_map(|run| run.records.iter()) {
        let table = &relation["to"]["table"];
        if relation["type"] == "writes"
            && let (Some(namespace), Some(name)) =
                (table["namespace"][0].as_str(), str_at(table, "name"))
        {
            tables
                .entry(namespace.to_owned())
                .or_default()
                .insert(name.to_owned());
        }
    }
    let layers: Vec<Value> = LAYERS
        .iter()
        .map(|layer| json!({"name": layer, "tables": tables.get(*layer).map_or(0, BTreeSet::len)}))
        .collect();
    json!({
        "environment": sources.environment,
        "layers": layers,
        "dbt": dbt(sources, snapshot),
        "dlt": dlt(sources, snapshot),
        "problems": snapshot.problems,
    })
}

fn dbt(sources: &Sources, snapshot: &Snapshot) -> Value {
    if sources.dbt.is_none() {
        return Value::Null;
    }
    let runs: Vec<Value> = snapshot.dbt_runs.iter().filter_map(job_run).collect();
    json!({"runs": runs.len(), "last_run": runs.first()})
}

fn dlt(sources: &Sources, snapshot: &Snapshot) -> Value {
    if sources.dlt_runs.is_none() {
        return Value::Null;
    }
    let loads: Vec<Value> = snapshot.dlt_loads.iter().filter_map(job_run).collect();
    let pipelines: BTreeSet<&str> = loads
        .iter()
        .filter_map(|load| str_at(&load["attributes"], "pipeline"))
        .collect();
    json!({"loads": loads.len(), "pipelines": pipelines, "last_load": loads.first()})
}

/// The run's `job-run` resource: its key and attributes.
fn job_run(run: &Run) -> Option<Value> {
    let record = records(run, "resource", "job-run").next()?;
    let mut out = Map::new();
    out.insert("key".into(), record["key"].clone());
    out.insert("attributes".into(), record["attributes"].clone());
    Some(Value::Object(out))
}

pub(crate) fn records<'a>(
    run: &'a Run,
    record: &'a str,
    kind: &'a str,
) -> impl Iterator<Item = &'a Value> {
    run.records
        .iter()
        .filter(move |r| r["record"] == record && r["kind"] == kind)
}

pub(crate) fn str_at<'a>(value: &'a Value, field: &str) -> Option<&'a str> {
    value.get(field).and_then(Value::as_str)
}
