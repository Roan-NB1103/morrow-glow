//! The metrics API against a fake model editor: requests are passed on, answers and refusals come
//! back as they are, and the answers fit the OpenAPI document.

mod common;

use common::fake::{self, call, closed_url, config};
use morrow_glow_control_plane::{OPENAPI, editor};
use serde_json::{Value, json};
use std::time::Duration;

const JSON: &str = "application/json";
const VALUES: &str = "/api/v1/metrics/values";
const ASKED: &str = r#"{"metrics":["total_revenue"],"dimensions":["gold.dim_store.store_id"],"grain":"week","period":{"start":"2025-12-10","end":"2025-12-20"},"filters":[{"dimension":"gold.dim_store.store_id","operator":"any_of","values":["S05",null]}]}"#;

fn data() -> Value {
    json!({"from": "2025-12-07", "through": "2026-01-05", "complete_from": "2025-12-09", "complete_through": null})
}

fn metrics() -> Value {
    json!({"metrics": [{
        "name": "total_revenue", "label": "Total revenue", "description": "Sales less returns.", "category": "Sales",
        "custom": false, "unit": {"kind": "currency"}, "table": "gold.fct_order_items",
        "date_column": "payment_completed_date_local", "grains": ["day", "week", "month"],
        "dimensions": [{"name": "gold.dim_store.store_id", "label": "Store"}],
        "data": data(), "problem": null, "warnings": [],
    }]})
}

fn result() -> Value {
    json!({
        "metrics": [{"name": "total_revenue", "unit": {"kind": "currency", "code": "USD"}, "data": null, "warnings": []}],
        "period": {"start": "2025-12-10", "end": "2025-12-20"},
        "total": ["61884.68"],
        "line": [{"start": "2025-12-08", "complete": [false], "values": ["61884.68"]}],
        "groups": [{"keys": ["S05"], "labels": ["Ulviwick store"], "values": ["61884.68"]}],
        "points": [{"start": "2025-12-08", "group": 0, "complete": [false], "values": [null]}],
        "groups_count": 1, "sql": "SELECT 1", "elapsed_ms": 560,
    })
}

fn values() -> Value {
    json!({"values": [{"key": "S05", "label": "Ulviwick store"}, {"key": null, "label": null}], "truncated": false})
}

async fn service() -> String {
    fake::serve(Duration::ZERO, |request, body| match request {
        "GET /metrics" => (200, metrics()),
        "POST /metrics/query" if *body == serde_json::from_str::<Value>(ASKED).unwrap() => {
            (200, result())
        }
        "POST /metrics/query" => (
            422,
            json!({"code": "mixed_currencies", "detail": "The amounts are in EUR, USD."}),
        ),
        "GET /metrics/values?dimension=gold.dim_store.a%20b" => (200, values()),
        _ => (404, json!({"code": "not_found", "detail": request})),
    })
    .await
}

/// `value` fits `schema`, whose objects may have only the fields that it names.
fn fits(value: &Value, schema: &Value, at: &str) {
    let doc: Value = serde_json::from_str(OPENAPI).unwrap();
    if let Some(name) = schema["$ref"].as_str() {
        let name = name.rsplit('/').next().unwrap();
        return fits(value, &doc["components"]["schemas"][name], at);
    }
    if let Some(choices) = schema["oneOf"].as_array() {
        let choice = usize::from(!value.is_null());
        return fits(value, &choices[choice], at);
    }
    if let Some(allowed) = schema["enum"].as_array() {
        assert!(allowed.contains(value), "{at}: {value}");
    }
    match value {
        Value::Object(fields) => {
            for name in schema["required"].as_array().unwrap() {
                assert!(
                    fields.contains_key(name.as_str().unwrap()),
                    "{at}: no {name}"
                );
            }
            for (name, value) in fields {
                let property = &schema["properties"][name];
                assert!(property.is_object(), "{at}: {name} is not in the document");
                fits(value, property, &format!("{at}.{name}"));
            }
        }
        Value::Array(items) => {
            for item in items {
                fits(item, &schema["items"], at);
            }
        }
        _ => {
            let kind = match value {
                Value::Null => "null",
                Value::Bool(_) => "boolean",
                Value::Number(_) => "integer",
                _ => "string",
            };
            let types = &schema["type"];
            assert!(
                schema["enum"].is_array()
                    || types == kind
                    || types.as_array().is_some_and(|t| t.contains(&json!(kind))),
                "{at}: {kind}"
            );
        }
    }
}

#[tokio::test]
async fn answers_are_passed_on_and_fit_the_document() {
    let config = config(None, Some(&service().await));
    let named = |name: &str| json!({"$ref": format!("#/components/schemas/{name}")});
    let ask = Some((JSON, ASKED));
    let one_dimension = format!("{VALUES}?dimension=gold.dim_store.a%20b");
    for (method, path, body, answer, schema) in [
        ("GET", "/api/v1/metrics", None, metrics(), "Metrics"),
        (
            "POST",
            "/api/v1/metrics/query",
            ask,
            result(),
            "MetricResult",
        ),
        (
            "GET",
            one_dimension.as_str(),
            None,
            values(),
            "DimensionValues",
        ),
    ] {
        let (status, body, _) = call(&config, method, path, body).await;
        assert_eq!((status, &body), (200, &answer), "{path}");
        fits(&body, &named(schema), schema);
    }
    fits(
        &serde_json::from_str(ASKED).unwrap(),
        &named("MetricQuery"),
        "query",
    );
}

#[tokio::test]
async fn a_refusal_keeps_its_code_and_reason() {
    let config = config(None, Some(&service().await));
    let (status, body, _) =
        call(&config, "POST", "/api/v1/metrics/query", Some((JSON, "{}"))).await;
    assert_eq!((status, &body["code"]), (422, &json!("mixed_currencies")));
    assert_eq!(body["detail"], "The amounts are in EUR, USD.");
}

#[tokio::test]
async fn a_malformed_request_goes_no_further() {
    let config = config(None, Some(&closed_url()));
    let long = format!(
        "{VALUES}?dimension={}",
        "a".repeat(editor::MAX_DIMENSION_BYTES + 1)
    );
    for path in [
        VALUES,
        &long,
        &format!("{VALUES}?dimension=a&limit=1"),
        &format!("{VALUES}?of=a"),
    ] {
        let (status, _, _) = call(&config, "GET", path, None).await;
        assert_eq!(status, 400, "{path}");
    }
    let (status, _, _) = call(&config, "POST", "/api/v1/metrics/query", Some((JSON, "[]"))).await;
    assert_eq!(status, 400);
}

#[tokio::test]
async fn without_the_editor_the_reason_is_told() {
    for (editor, code) in [
        (None, "editor_not_configured"),
        (Some(closed_url()), "editor_unavailable"),
    ] {
        let config = config(None, editor.as_deref());
        for (method, path, body) in [
            ("GET", "/api/v1/metrics".to_owned(), None),
            (
                "POST",
                "/api/v1/metrics/query".to_owned(),
                Some((JSON, ASKED)),
            ),
            ("GET", format!("{VALUES}?dimension=a"), None),
        ] {
            let (status, body, _) = call(&config, method, &path, body).await;
            assert_eq!((status, &body["code"]), (503, &json!(code)), "{path}");
        }
    }
}

#[test]
fn the_limit_of_a_dimension_matches_the_document() {
    let doc: Value = serde_json::from_str(OPENAPI).unwrap();
    let parameter = &doc["paths"][VALUES]["get"]["parameters"][0];
    assert_eq!(
        parameter["schema"]["maxLength"],
        editor::MAX_DIMENSION_BYTES
    );
}
