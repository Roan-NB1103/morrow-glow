//! The limits the code enforces are the ones the OpenAPI document publishes
//! (ADR-0022: one name per value; the document is the API's contract).

use morrow_glow_control_plane::{OPENAPI, runs};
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
    let key = &doc["paths"]["/api/v1/runs"]["post"]["requestBody"]["content"]["application/json"]["schema"]
        ["properties"]["idempotency_key"]["pattern"];
    assert_eq!(
        key,
        &format!("^[A-Za-z0-9_-]{{1,{}}}$", runs::MAX_KEY_CHARS)
    );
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
