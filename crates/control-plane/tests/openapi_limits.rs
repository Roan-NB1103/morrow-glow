//! The limits the code enforces are the ones the OpenAPI document publishes
//! (ADR-0022: one name per value; the document is the API's contract).

use morrow_glow_control_plane::editor::{self, ModelId};
use morrow_glow_control_plane::{OPENAPI, dbt_docs, runs};
use serde_json::Value;

fn parameter<'a>(doc: &'a Value, path: &str, method: &str, name: &str) -> &'a Value {
    doc["paths"][path][method]["parameters"]
        .as_array()
        .and_then(|ps| ps.iter().find(|p| p["name"] == name))
        .map(|p| &p["schema"])
        .unwrap_or_else(|| panic!("{method} {path} has no parameter {name}"))
}

#[test]
fn page_sizes_and_lengths_match_the_document() {
    let doc: Value = serde_json::from_str(OPENAPI).unwrap();
    let list = parameter(&doc, "/api/v1/runs", "get", "limit");
    assert_eq!(list["default"], runs::DEFAULT_RUNS);
    assert_eq!(list["maximum"], runs::MAX_RUNS);
    let events = parameter(&doc, "/api/v1/runs/{id}/events", "get", "limit");
    assert_eq!(events["default"], runs::DEFAULT_EVENTS);
    assert_eq!(events["maximum"], runs::MAX_EVENTS);
    let after = parameter(&doc, "/api/v1/runs/{id}/events", "get", "after");
    assert_eq!(after["maxLength"], runs::MAX_CURSOR_BYTES);
    let file = parameter(&doc, "/api/v1/runs/{id}/output", "get", "file");
    assert_eq!(file["maxLength"], runs::MAX_FILE_KEY_BYTES);
    let docs = parameter(&doc, "/api/v1/dbt-docs", "get", "file");
    assert_eq!(docs["maxLength"], dbt_docs::FILE_MAX_CHARS);
    let key = &doc["paths"]["/api/v1/runs"]["post"]["requestBody"]["content"]["application/json"]["schema"]
        ["properties"]["idempotency_key"]["pattern"];
    assert_eq!(
        key,
        &format!("^[A-Za-z0-9_-]{{1,{}}}$", runs::MAX_KEY_CHARS)
    );
}

#[test]
fn the_editors_limits_match_the_document() {
    let doc: Value = serde_json::from_str(OPENAPI).unwrap();
    let schemas = &doc["components"]["schemas"];
    let sql = &schemas["Sql"]["properties"]["sql"];
    assert_eq!(sql["maxLength"], editor::MAX_SQL_BYTES);
    let bytes = format!("at most {} bytes", editor::MAX_SQL_BYTES);
    assert!(sql["description"].as_str().unwrap().contains(&bytes));
    assert_eq!(
        schemas["QueryResult"]["properties"]["rows"]["maxItems"],
        morrow_glow_defaults::MODEL_PREVIEW_MAX_COUNT
    );
    let name = format!("[a-z][a-z0-9_]{{0,{}}}$", editor::MAX_NAME_CHARS - 1);
    assert_eq!(
        schemas["ModelSchema"]["enum"],
        serde_json::json!(editor::MODEL_SCHEMAS)
    );
    for method in ["put", "delete"] {
        let parameter = parameter(&doc, "/api/v1/models/{schema}/{name}", method, "name");
        assert_eq!(parameter["pattern"], format!("^{name}"));
    }
    let run = &doc["paths"]["/api/v1/runs"]["post"]["requestBody"]["content"]["application/json"]["schema"];
    let schemas = editor::MODEL_SCHEMAS.join("|");
    assert_eq!(
        run["properties"]["model"]["pattern"],
        format!("^({schemas})\\.{name}")
    );
    let valid = |name: &str| ModelId::new("silver", name).is_some();
    assert!(valid(&"a".repeat(editor::MAX_NAME_CHARS)));
    for bad in ["", "1a", "_a", "A", "a-b", "a/b", "a.b", "é"] {
        assert!(!valid(bad), "{bad}");
    }
    assert!(!valid(&"a".repeat(editor::MAX_NAME_CHARS + 1)));
    for bad in [
        "orders",
        "bronze.orders",
        "Gold.orders",
        ".orders",
        "gold.",
        "a.gold.orders",
    ] {
        assert_eq!(ModelId::parse(bad), None, "{bad}");
    }
}

#[test]
fn output_limit_matches_the_description() {
    let output = OPENAPI.contains(&format!(
        "at most {} KiB of each stream",
        runs::MAX_OUTPUT_BYTES >> 10
    ));
    assert!(
        output,
        "the output limit in openapi.json differs from MAX_OUTPUT_BYTES"
    );
}
