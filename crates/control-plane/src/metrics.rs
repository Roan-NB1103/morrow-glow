//! `GET /api/v1/metrics`: the revenue metric definitions and their values per
//! day and in total.
//!
//! Until the metric layer exists (MetricFlow, roadmap week 9), the values are
//! the recorded result of the metric golden query (`demo/dbt/golden/`), read
//! from the file given with `--metrics`, and the definitions are the ones
//! that query proposes. Both say so in the answer (`source.kind` and each
//! definition's `status`), so the screen can label them.

use crate::store::Sources;
use serde_json::{Value, json};
use std::fs;

/// Larger files are refused.
pub const MAX_BYTES: u64 = 4 * 1024 * 1024;
/// Daily rows beyond this are dropped and `truncated` is set.
pub const MAX_DAYS: usize = 1000;

/// The definitions of `demo/dbt/golden/revenue_metrics.sql` (proposed,
/// waiting for the founder's decision): name, label, unit, definition.
pub const DEFINITIONS: [(&str, &str, &str, &str); 5] = [
    (
        "total_revenue",
        "Total revenue",
        "currency",
        "gross_revenue - returned_amount",
    ),
    (
        "gross_revenue",
        "Gross revenue",
        "currency",
        "sum of line_amount of the counted orders' lines",
    ),
    (
        "returned_amount",
        "Returned amount",
        "currency",
        "sum of refund_amount of the counted orders' lines",
    ),
    (
        "order_count",
        "Orders",
        "count",
        "orders whose latest status is not 'cancelled'",
    ),
    (
        "average_order_value",
        "Average order value",
        "currency",
        "total_revenue / order_count, rounded half up to cents",
    ),
];

pub fn metrics(sources: &Sources) -> Value {
    let definitions: Vec<Value> = DEFINITIONS
        .iter()
        .map(|(name, label, unit, definition)| {
            json!({"name": name, "label": label, "unit": unit, "definition": definition,
                   "grain": "order date in the store's time zone", "status": "proposed"})
        })
        .collect();
    let mut answer = json!({
        "definitions": definitions, "source": null, "daily": [], "totals": [],
        "truncated": false, "problems": [],
    });
    let Some(path) = &sources.metrics else {
        return answer;
    };
    match read(path) {
        Ok(file) => {
            let rows = file["rows"].as_array().cloned().unwrap_or_default();
            let (totals, daily): (Vec<Value>, Vec<Value>) = rows
                .into_iter()
                .filter(|row| row.is_object())
                .partition(|row| row["grain"] == "total");
            answer["truncated"] = json!(daily.len() > MAX_DAYS);
            answer["daily"] = json!(daily.into_iter().take(MAX_DAYS).collect::<Vec<_>>());
            answer["totals"] = json!(totals);
            answer["source"] = json!({
                "kind": "golden-result",
                "description": file["description"],
                "through_batch": file["through_batch"],
            });
        }
        Err(problem) => answer["problems"] = json!([problem]),
    }
    answer
}

fn read(path: &std::path::Path) -> Result<Value, String> {
    let size = fs::metadata(path)
        .map_err(|e| format!("the metrics file cannot be read: {e}"))?
        .len();
    if size > MAX_BYTES {
        return Err(format!("the metrics file is larger than {MAX_BYTES} bytes"));
    }
    let text =
        fs::read_to_string(path).map_err(|e| format!("the metrics file cannot be read: {e}"))?;
    let value: Value =
        serde_json::from_str(&text).map_err(|e| format!("the metrics file is not JSON: {e}"))?;
    if value["rows"].is_array() {
        Ok(value)
    } else {
        Err("the metrics file has no rows".to_owned())
    }
}
