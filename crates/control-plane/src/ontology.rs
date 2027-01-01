//! `GET /api/v1/ontology`: the project's ontology, read through Open
//! Ontologies (ADR-0003).
//!
//! The adapter starts the pinned `open-ontologies` binary as a child process
//! and speaks MCP to it over stdio (newline-delimited JSON-RPC), so the engine
//! has no network port. Only these tools are enabled (`--tools-allow`):
//! `onto_load` for the project's Turtle file, passed inline; `onto_stats` and
//! `onto_query` for fixed SPARQL queries written here; and, as decided on
//! 2026-12-24 (roadmap "Re-plan 2026-12-24", decision 2), `onto_reason`
//! (OWL 2 RL, inferences kept in their own graph), `onto_lint`,
//! `onto_enforce` (pack `generic`) and `onto_shacl` (the project's
//! `shapes.ttl` beside the ontology, inline), each with fixed arguments and
//! verified to use the in-memory store and its data directory only. Nothing a
//! caller sends reaches the engine. The child gets a fresh data directory, an empty
//! environment and a time limit, and is killed when the answer is read. The
//! answer is cached until the ontology file or the engine changes.
//!
//! Each answer is then checked against the newest dbt run (`check`): every
//! class's Gold table and every property's column must exist there, so a
//! mapping that names a table or column the project does not have shows up.

use crate::overview::{records, str_at};
use crate::store::{Snapshot, Sources};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};
use std::io::{BufRead, BufReader, Write};
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::sync::mpsc;
use std::time::{Duration, SystemTime};

/// Larger ontology files are refused.
pub const MAX_BYTES: u64 = 2 * 1024 * 1024;
/// The whole exchange with the engine must finish within this time.
pub const TIMEOUT: Duration = Duration::from_secs(20);
/// The only tools the engine offers to the adapter.
pub const TOOLS: &str =
    "onto_load,onto_stats,onto_query,onto_reason,onto_lint,onto_enforce,onto_shacl";
/// The reasoning profile: OWL 2 RL, a rule set that always terminates.
pub const PROFILE: &str = "owl-rl";
/// The SHACL shapes file, beside the ontology file.
pub const SHAPES: &str = "shapes.ttl";
/// The most classes, properties or inferred triples one answer lists: far
/// more than the demo ontology has, small enough for one screen to draw
/// (project choice).
pub const MAX_TERMS: u32 = 2000;

const CLASSES: &str = "PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?c ?label ?comment ?parent ?table WHERE {
  ?c a owl:Class . FILTER(isIRI(?c))
  OPTIONAL { ?c rdfs:label ?label }
  OPTIONAL { ?c rdfs:comment ?comment }
  OPTIONAL { ?c rdfs:subClassOf ?parent . FILTER(isIRI(?parent)) }
  OPTIONAL { ?c <https://example.org/morrow-glow/meta#table> ?table }
} ORDER BY ?c";

const PROPERTIES: &str = "PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?p ?kind ?label ?comment ?domain ?range ?column WHERE {
  VALUES ?kind { owl:ObjectProperty owl:DatatypeProperty }
  ?p a ?kind .
  OPTIONAL { ?p rdfs:label ?label }
  OPTIONAL { ?p rdfs:comment ?comment }
  OPTIONAL { ?p rdfs:domain ?domain }
  OPTIONAL { ?p rdfs:range ?range }
  OPTIONAL { ?p <https://example.org/morrow-glow/meta#column> ?column }
} ORDER BY ?p";

const HEADER: &str = "PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?o ?label ?version WHERE {
  ?o a owl:Ontology .
  OPTIONAL { ?o rdfs:label ?label }
  OPTIONAL { ?o owl:versionInfo ?version }
} LIMIT 1";

/// The feature was not chosen, or its engine is still being installed
/// (`features.rs`).
const NOT_INSTALLED: &str = "The ontology is not installed yet. If it is not being installed now, `morrow-glow up --select` adds it; the data is kept.";

const NO_RUN: &str = "no dbt run to check against";

/// The last answer, for this ontology file and engine and when the file, its
/// shapes and the engine were changed.
type Key = (
    std::path::PathBuf,
    std::path::PathBuf,
    SystemTime,
    Option<SystemTime>,
    Option<SystemTime>,
);
static CACHE: Mutex<Option<(Key, Value)>> = Mutex::new(None);

pub fn ontology(sources: &Sources, snapshot: &Snapshot) -> Value {
    let mut value = engine_answer(sources);
    check(&mut value, sources, snapshot);
    value
}

/// Checks the ontology's mappings against the tables of the newest dbt run:
/// `check` on each class with a table and each property with a column is
/// `found`, `missing` or `unchecked` (with `check_reason`), and
/// `catalog_check` sums them up.
///
/// A property's column is looked up in the table of its domain class or the
/// nearest ancestor that has one. Columns are the ones the dbt project
/// declares in YAML (the connector's `columns`); a table without declared
/// columns leaves its properties `unchecked`.
pub fn check(value: &mut Value, sources: &Sources, snapshot: &Snapshot) {
    let run = sources.dbt.as_ref().and(snapshot.dbt_runs.first());
    // "schema.name" -> declared columns, if any.
    let tables: Option<BTreeMap<String, Option<BTreeSet<String>>>> = run.map(|run| {
        records(run, "resource", "dbt-model")
            .filter_map(|r| {
                let a = &r["attributes"];
                let name = str_at(a, "alias").or_else(|| str_at(a, "name"))?;
                let columns = a["columns"].as_array().map(|c| {
                    c.iter()
                        .filter_map(Value::as_str)
                        .map(str::to_owned)
                        .collect()
                });
                Some((format!("{}.{name}", str_at(a, "schema")?), columns))
            })
            .collect()
    });
    let classes: BTreeMap<String, (Vec<String>, Option<String>)> = value["classes"]
        .as_array()
        .map(|cs| {
            cs.iter()
                .filter_map(|c| {
                    let parents = c["parents"]
                        .as_array()
                        .map(|p| {
                            p.iter()
                                .filter_map(Value::as_str)
                                .map(str::to_owned)
                                .collect()
                        })
                        .unwrap_or_default();
                    Some((
                        str_at(c, "iri")?.to_owned(),
                        (parents, str_at(c, "table").map(str::to_owned)),
                    ))
                })
                .collect()
        })
        .unwrap_or_default();
    // The table of a class or its nearest ancestor (breadth first, cycle safe).
    let table_of = |iri: &str| -> Option<String> {
        let mut queue = std::collections::VecDeque::from([iri.to_owned()]);
        let mut seen = BTreeSet::new();
        while let Some(c) = queue.pop_front() {
            if !seen.insert(c.clone()) {
                continue;
            }
            let (parents, table) = classes.get(&c)?;
            if table.is_some() {
                return table.clone();
            }
            queue.extend(parents.iter().cloned());
        }
        None
    };
    let mut count = BTreeMap::<(&str, &str), usize>::new();
    if let Some(cs) = value["classes"].as_array_mut() {
        for c in cs {
            let Some(table) = str_at(c, "table").map(str::to_owned) else {
                continue;
            };
            let (status, reason) = match &tables {
                None => ("unchecked", Some(NO_RUN)),
                Some(t) if t.contains_key(&table) => ("found", None),
                Some(_) => ("missing", Some("the newest dbt run has no such table")),
            };
            *count.entry(("tables", status)).or_default() += 1;
            c["check"] = json!(status);
            c["check_reason"] = json!(reason);
        }
    }
    if let Some(ps) = value["properties"].as_array_mut() {
        for p in ps {
            let Some(column) = str_at(p, "column").map(str::to_owned) else {
                continue;
            };
            let domain = str_at(p, "domain");
            let table = domain.and_then(table_of);
            let (status, reason) = match (&tables, domain, &table) {
                (None, _, _) => ("unchecked", NO_RUN),
                (_, None, _) => ("unchecked", "the property has no rdfs:domain"),
                (_, _, None) => (
                    "unchecked",
                    "neither the domain class nor its ancestors map to a table",
                ),
                (Some(t), _, Some(table)) => match t.get(table) {
                    Some(Some(columns)) if columns.contains(&column) => ("found", ""),
                    Some(Some(_)) => ("missing", "the table declares no such column"),
                    Some(None) => ("unchecked", "the table declares no columns"),
                    None => ("unchecked", "the newest dbt run has no such table"),
                },
            };
            *count.entry(("columns", status)).or_default() += 1;
            p["table"] = json!(table);
            p["check"] = json!(status);
            p["check_reason"] = json!((!reason.is_empty()).then_some(reason));
        }
    }
    let sum = |kind| {
        json!({
            "found": count.get(&(kind, "found")).copied().unwrap_or(0),
            "missing": count.get(&(kind, "missing")).copied().unwrap_or(0),
            "unchecked": count.get(&(kind, "unchecked")).copied().unwrap_or(0),
        })
    };
    let job = run.and_then(|run| records(run, "resource", "job-run").next());
    value["catalog_check"] = json!({
        "run": job.map(|j| j["key"].clone()),
        "tables": sum("tables"),
        "columns": sum("columns"),
    });
}

fn engine_answer(sources: &Sources) -> Value {
    let empty = |problem: Option<String>| {
        json!({"engine": null, "ontology": null, "classes": [], "properties": [],
               "reasoning": null, "inferred": [], "findings": [], "validation": null,
               "problems": problem.map_or_else(Vec::new, |p| vec![p])})
    };
    let (Some(file), Some(engine)) = (&sources.ontology, &sources.open_ontologies) else {
        return empty(Some(
            "the ontology is not configured (--ontology and --open-ontologies)".to_owned(),
        ));
    };
    if !sources.has(crate::features::ONTOLOGY) || !engine.exists() {
        return empty(Some(NOT_INSTALLED.to_owned()));
    }
    let modified = std::fs::metadata(file).and_then(|m| m.modified());
    let Ok(modified) = modified else {
        return empty(Some("the ontology file cannot be read".to_owned()));
    };
    let mut cache = CACHE
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    // The shapes file is read in the same answer: its change counts too.
    let shapes = std::fs::metadata(file.with_file_name(SHAPES))
        .and_then(|m| m.modified())
        .ok();
    let installed = std::fs::metadata(engine).and_then(|m| m.modified()).ok();
    let key = (file.clone(), engine.clone(), modified, shapes, installed);
    if let Some((cached, value)) = cache.as_ref()
        && *cached == key
    {
        return value.clone();
    }
    match read(file, engine) {
        Ok(value) => {
            *cache = Some((key, value.clone()));
            value
        }
        Err(problem) => empty(Some(problem)),
    }
}

fn read(file: &Path, engine: &Path) -> Result<Value, String> {
    let size = std::fs::metadata(file).map_err(|e| e.to_string())?.len();
    if size > MAX_BYTES {
        return Err(format!(
            "the ontology file is larger than {MAX_BYTES} bytes"
        ));
    }
    let turtle = std::fs::read_to_string(file).map_err(|e| format!("the ontology file: {e}"))?;
    let mut session = Session::start(engine)?;
    let result = (|| {
        let info = session.request(
            "initialize",
            json!({
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "morrow-glow-control-plane", "version": crate::VERSION}}),
        )?;
        session.notify("notifications/initialized")?;
        let loaded = session.tool("onto_load", json!({"turtle": turtle}))?;
        if loaded["ok"] != true {
            return Err(format!("the engine did not load the ontology: {loaded}"));
        }
        let stats = session.tool("onto_stats", json!({}))?;
        let header = rows(&session.tool("onto_query", json!({"query": HEADER}))?);
        let classes = classes(&rows(&session.tool(
            "onto_query",
            json!({"query": format!("{CLASSES} LIMIT {MAX_TERMS}")}),
        )?));
        let properties = properties(&rows(&session.tool(
            "onto_query",
            json!({"query": format!("{PROPERTIES} LIMIT {MAX_TERMS}")}),
        )?));
        let head = header.first().cloned().unwrap_or_default();
        let mut findings = Vec::new();
        let lint = session.tool("onto_lint", json!({"input": turtle, "inline": true}))?;
        findings.extend(lint_findings(&lint));
        let enforce = session.tool("onto_enforce", json!({"rule_pack": "generic"}))?;
        findings.extend(enforce_findings(&enforce));
        let validation = match shapes_of(file)? {
            Some((name, shapes)) => {
                let report =
                    session.tool("onto_shacl", json!({"shapes": shapes, "inline": true}))?;
                findings.extend(shacl_findings(&report));
                json!({"shapes": name, "conforms": report.get("conforms"),
                       "focus_nodes": report.get("focus_nodes"),
                       "violations": report.get("violation_count"),
                       "error": report.get("error")})
            }
            None => Value::Null,
        };
        // Reasoning last: it adds the inference graph to the store.
        let reasoned = session.tool(
            "onto_reason",
            json!({"profile": PROFILE, "materialize": true, "inference_graph": true}),
        )?;
        let inferred = match reasoned["inference_graph"].as_str() {
            Some(graph) if iri_ok(graph) => rows(&session.tool(
                "onto_query",
                json!({"query": format!(
                    "SELECT ?s ?p ?o WHERE {{ GRAPH <{graph}> {{ ?s ?p ?o }} }} ORDER BY ?s ?p ?o LIMIT {MAX_TERMS}"
                )}),
            )?)
            .into_iter()
            .map(|r| json!({"subject": r.get("s"), "predicate": r.get("p"), "object": r.get("o")}))
            .collect(),
            _ => Vec::new(),
        };
        Ok(json!({
            "engine": {"name": info["serverInfo"]["name"], "version": info["serverInfo"]["version"]},
            "ontology": {
                "iri": head.get("o"), "label": head.get("label"), "version": head.get("version"),
                "file": file.file_name().map(|n| n.to_string_lossy()),
                "triples": stats.get("triples").or_else(|| stats.get("triple_count")),
            },
            "classes": classes, "properties": properties,
            "reasoning": {
                "profile": reasoned.get("profile_used").cloned().unwrap_or(json!(PROFILE)),
                "inferred_count": reasoned.get("inferred_count"),
                "fixpoint_reached": reasoned.get("fixpoint_reached"),
                "error": reasoned.get("error"),
            },
            "inferred": inferred,
            "findings": findings,
            "validation": validation,
            "problems": [],
        }))
    })();
    session.stop();
    result
}

/// The shapes file beside the ontology, if there is one: (file name, text).
fn shapes_of(file: &Path) -> Result<Option<(String, String)>, String> {
    let path = file.with_file_name(SHAPES);
    match std::fs::metadata(&path) {
        Err(_) => Ok(None),
        Ok(m) if m.len() > MAX_BYTES => Err(format!("{SHAPES} is larger than {MAX_BYTES} bytes")),
        Ok(_) => std::fs::read_to_string(&path)
            .map(|text| Some((SHAPES.to_owned(), text)))
            .map_err(|e| format!("{SHAPES}: {e}")),
    }
}

/// An IRI safe to write between angle brackets in a query.
fn iri_ok(iri: &str) -> bool {
    iri.starts_with("http")
        && !iri
            .chars()
            .any(|c| c.is_whitespace() || "<>\"{}|^`\\".contains(c))
}

fn strip(iri: &str) -> String {
    iri.trim_start_matches('<').trim_end_matches('>').to_owned()
}

fn finding(source: &str, severity: &str, rule: &str, entity: Option<&str>, message: &str) -> Value {
    json!({"source": source, "severity": severity.to_lowercase(), "rule": rule,
           "entity": entity.map(strip), "message": message})
}

fn tool_error(source: &str, result: &Value) -> Vec<Value> {
    result["error"]
        .as_str()
        .map(|e| vec![finding(source, "error", "tool_error", None, e)])
        .unwrap_or_default()
}

/// `onto_lint`: issues with an entity, a type and a severity.
fn lint_findings(result: &Value) -> Vec<Value> {
    let mut out = tool_error("lint", result);
    for i in result["issues"].as_array().into_iter().flatten() {
        out.push(finding(
            "lint",
            i["severity"].as_str().unwrap_or("warning"),
            i["type"].as_str().unwrap_or("issue"),
            i["entity"].as_str(),
            i["message"].as_str().unwrap_or(""),
        ));
    }
    out
}

/// `onto_enforce`: the rule pack's violations.
fn enforce_findings(result: &Value) -> Vec<Value> {
    let mut out = tool_error("enforce", result);
    for v in result["violations"].as_array().into_iter().flatten() {
        out.push(finding(
            "enforce",
            v["severity"].as_str().unwrap_or("warning"),
            v["rule"]
                .as_str()
                .or(v["rule_id"].as_str())
                .unwrap_or("rule"),
            v["entity"].as_str().or(v["focus_node"].as_str()),
            v["message"].as_str().unwrap_or(""),
        ));
    }
    out
}

/// `onto_shacl`: the validation report's results.
fn shacl_findings(result: &Value) -> Vec<Value> {
    let mut out = tool_error("shacl", result);
    for v in result["violations"].as_array().into_iter().flatten() {
        out.push(finding(
            "shacl",
            v["severity"].as_str().unwrap_or("violation"),
            v["constraint"].as_str().unwrap_or("constraint"),
            v["focus_node"].as_str(),
            v["message"].as_str().unwrap_or(""),
        ));
    }
    out
}

/// The SELECT result's rows as variable → value (IRI or literal text).
fn rows(result: &Value) -> Vec<BTreeMap<String, String>> {
    let bindings = result["results"]
        .as_array()
        .or_else(|| result["results"]["bindings"].as_array())
        .or_else(|| result["rows"].as_array())
        .cloned()
        .unwrap_or_default();
    bindings
        .iter()
        .filter_map(Value::as_object)
        .map(|row| {
            row.iter()
                .filter_map(|(k, v)| text(v).map(|t| (k.clone(), t)))
                .collect()
        })
        .collect()
}

/// A binding's text: `<iri>` → iri, `"lit"@en` / `"lit"^^<type>` → lit.
fn text(v: &Value) -> Option<String> {
    let s = match v {
        Value::String(s) => s.clone(),
        Value::Object(o) => o.get("value")?.as_str()?.to_owned(),
        _ => return None,
    };
    if let Some(iri) = s.strip_prefix('<').and_then(|r| r.strip_suffix('>')) {
        return Some(iri.to_owned());
    }
    if let Some(rest) = s.strip_prefix('"')
        && let Some(end) = rest.rfind('"')
    {
        return Some(rest[..end].replace("\\\"", "\"").replace("\\n", "\n"));
    }
    Some(s)
}

fn classes(rows: &[BTreeMap<String, String>]) -> Vec<Value> {
    let mut by: BTreeMap<String, Value> = BTreeMap::new();
    for row in rows {
        let Some(iri) = row.get("c") else { continue };
        let entry = by.entry(iri.clone()).or_insert_with(|| {
            json!({"iri": iri, "name": local(iri), "label": row.get("label"),
                   "comment": row.get("comment"), "parents": [], "table": row.get("table")})
        });
        if let Some(parent) = row.get("parent")
            && let Some(parents) = entry["parents"].as_array_mut()
            && !parents.iter().any(|p| p == parent.as_str())
        {
            parents.push(json!(parent));
        }
    }
    by.into_values().collect()
}

fn properties(rows: &[BTreeMap<String, String>]) -> Vec<Value> {
    let mut by: BTreeMap<String, Value> = BTreeMap::new();
    for row in rows {
        let Some(iri) = row.get("p") else { continue };
        let kind = match row.get("kind").map(|k| local(k)) {
            Some("ObjectProperty") => "relation",
            _ => "attribute",
        };
        by.entry(iri.clone()).or_insert_with(|| {
            json!({"iri": iri, "name": local(iri), "kind": kind, "label": row.get("label"),
                   "comment": row.get("comment"), "domain": row.get("domain"),
                   "range": row.get("range"), "column": row.get("column")})
        });
    }
    by.into_values().collect()
}

/// The part of an IRI after `#` or the last `/`.
fn local(iri: &str) -> &str {
    iri.rsplit(['#', '/']).next().unwrap_or(iri)
}

/// One running engine: requests on its stdin, answers read off its stdout by
/// a thread, so that every wait has a deadline.
struct Session {
    child: Child,
    lines: mpsc::Receiver<String>,
    next: u64,
    deadline: std::time::Instant,
    _dir: TempDir,
}

impl Session {
    fn start(engine: &Path) -> Result<Self, String> {
        let dir = TempDir::new()?;
        let mut child = Command::new(engine)
            .arg("--data-dir")
            .arg(&dir.0)
            .args(["serve", "--tools-allow", TOOLS])
            .env_clear()
            .env("HOME", &dir.0)
            .current_dir(&dir.0)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|e| format!("Open Ontologies cannot be started: {e}"))?;
        let stdout = child.stdout.take().ok_or("no stdout")?;
        let (tx, lines) = mpsc::channel();
        std::thread::spawn(move || {
            for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                if tx.send(line).is_err() {
                    break;
                }
            }
        });
        Ok(Self {
            child,
            lines,
            next: 1,
            deadline: std::time::Instant::now() + TIMEOUT,
            _dir: dir,
        })
    }

    fn send(&mut self, message: &Value) -> Result<(), String> {
        let stdin = self.child.stdin.as_mut().ok_or("no stdin")?;
        writeln!(stdin, "{message}")
            .and_then(|()| stdin.flush())
            .map_err(|e| e.to_string())
    }

    fn notify(&mut self, method: &str) -> Result<(), String> {
        self.send(&json!({"jsonrpc": "2.0", "method": method}))
    }

    fn request(&mut self, method: &str, params: Value) -> Result<Value, String> {
        let id = self.next;
        self.next += 1;
        self.send(&json!({"jsonrpc": "2.0", "id": id, "method": method, "params": params}))?;
        loop {
            let left = self
                .deadline
                .saturating_duration_since(std::time::Instant::now());
            let line = self.lines.recv_timeout(left).map_err(|_| {
                format!(
                    "Open Ontologies did not answer {method} within {} s",
                    TIMEOUT.as_secs()
                )
            })?;
            let Ok(message) = serde_json::from_str::<Value>(&line) else {
                continue;
            };
            if message["id"] != json!(id) {
                continue;
            }
            if let Some(error) = message.get("error") {
                return Err(format!("Open Ontologies refused {method}: {error}"));
            }
            return Ok(message["result"].clone());
        }
    }

    /// A tool call; the tools answer one text item holding JSON.
    fn tool(&mut self, name: &str, arguments: Value) -> Result<Value, String> {
        let result = self.request("tools/call", json!({"name": name, "arguments": arguments}))?;
        let text = result["content"][0]["text"].as_str().unwrap_or("null");
        let value: Value =
            serde_json::from_str(text).map_err(|_| format!("{name} did not answer with JSON"))?;
        if result["isError"] == true || value.get("error").is_some() {
            return Err(format!(
                "{name} failed: {}",
                value.get("error").unwrap_or(&value)
            ));
        }
        Ok(value)
    }

    fn stop(mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

/// A fresh directory under the system's temporary directory, removed when dropped.
struct TempDir(std::path::PathBuf);

impl TempDir {
    fn new() -> Result<Self, String> {
        let nanos = SystemTime::now()
            .duration_since(SystemTime::UNIX_EPOCH)
            .map_or(0, |d| d.as_nanos());
        let dir = std::env::temp_dir().join(format!("mg-ontology-{}-{nanos}", std::process::id()));
        std::fs::create_dir(&dir).map_err(|e| format!("a data directory for the engine: {e}"))?;
        Ok(Self(dir))
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bindings_become_text() {
        assert_eq!(
            text(&json!("<https://x/y#Z>")).as_deref(),
            Some("https://x/y#Z")
        );
        assert_eq!(
            text(&json!("\"Order line\"@en")).as_deref(),
            Some("Order line")
        );
        assert_eq!(
            text(&json!("\"0.1\"^^<http://www.w3.org/2001/XMLSchema#string>")).as_deref(),
            Some("0.1")
        );
        assert_eq!(
            local("https://example.org/morrow-glow/retail#OrderLine"),
            "OrderLine"
        );
    }
}
