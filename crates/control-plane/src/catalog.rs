//! `GET /api/v1/catalog`: the tables of the newest dbt run and their
//! table-level lineage, from the dbt connector's records (ADR-0014): every
//! dbt source and model with its layer, and one edge per `depends_on`.
//! No query on the data itself.

use crate::overview::{LAYERS, records, str_at};
use crate::store::{Snapshot, Sources};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

/// At most this many tables are listed; `truncated` says when more exist.
pub const MAX_TABLES: usize = 500;

pub fn catalog(sources: &Sources, snapshot: &Snapshot) -> Value {
    if sources.dbt.is_none() {
        return json!({"run": null, "tables": [], "edges": [], "truncated": false});
    }
    let Some(run) = snapshot.dbt_runs.first() else {
        return json!({"run": null, "tables": [], "edges": [], "truncated": false});
    };
    // Tables by key, ordered by layer (bronze, silver, gold, then others) and name.
    let mut tables: Vec<Value> = records(run, "resource", "dbt-model")
        .filter_map(|resource| {
            let a = &resource["attributes"];
            let name = str_at(a, "alias").or_else(|| str_at(a, "name"))?;
            Some(json!({
                "key": resource["key"],
                "name": name,
                "layer": str_at(a, "schema"),
                "kind": str_at(a, "resource_type"),
                "materialized": str_at(a, "materialized"),
                "path": str_at(a, "original_file_path"),
            }))
        })
        .collect();
    tables.sort_by_key(|t| {
        let layer = t["layer"].as_str().unwrap_or_default();
        let rank = LAYERS
            .iter()
            .position(|l| *l == layer)
            .unwrap_or(LAYERS.len());
        (
            rank,
            layer.to_owned(),
            t["name"].as_str().unwrap_or_default().to_owned(),
        )
    });
    let truncated = tables.len() > MAX_TABLES;
    tables.truncate(MAX_TABLES);
    let listed: BTreeSet<&str> = tables.iter().filter_map(|t| t["key"].as_str()).collect();

    // `depends_on` points from a model to what it reads; an edge runs upstream -> downstream.
    let mut edges: BTreeSet<(&str, &str)> = BTreeSet::new();
    for relation in run
        .records
        .iter()
        .filter(|r| r["record"] == "relation" && r["type"] == "depends_on")
    {
        if let (Some(down), Some(up)) = (relation["from"].as_str(), relation["to"]["key"].as_str())
            && listed.contains(up)
            && listed.contains(down)
        {
            edges.insert((up, down));
        }
    }
    let mut upstream: BTreeMap<&str, Vec<&str>> = BTreeMap::new();
    let mut downstream: BTreeMap<&str, Vec<&str>> = BTreeMap::new();
    for (up, down) in &edges {
        upstream.entry(down).or_default().push(up);
        downstream.entry(up).or_default().push(down);
    }
    let edges: Vec<Value> = edges
        .iter()
        .map(|(up, down)| json!({"from": up, "to": down}))
        .collect();
    for table in &mut tables {
        let key = table["key"].as_str().unwrap_or_default().to_owned();
        table["upstream"] = json!(upstream.get(key.as_str()).cloned().unwrap_or_default());
        table["downstream"] = json!(downstream.get(key.as_str()).cloned().unwrap_or_default());
    }
    let job = records(run, "resource", "job-run").next();
    json!({
        "run": job.map(|j| json!({"key": j["key"], "generated_at": j["attributes"]["generated_at"]})),
        "tables": tables,
        "edges": edges,
        "truncated": truncated,
    })
}
