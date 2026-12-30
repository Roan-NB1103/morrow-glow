//! The SQL editor (ADR-0024): a client of the model-editor service
//! (demo/dbt/editor/server.py), which runs people's SQL and stores their dbt
//! models. The Control Plane is its only caller, over an internal network; the
//! contract is IF-EDITOR in docs/architecture/interfaces.md. The service's
//! answers are passed on as they are.

use crate::http1;
use bytes::Bytes;
use hyper::Method;
use serde_json::{Value, json};
use std::time::Duration;

pub const MAX_SQL_BYTES: usize = morrow_glow_defaults::MODEL_SQL_MAX_BYTES as usize;
pub const MAX_NAME_CHARS: usize = morrow_glow_defaults::MODEL_NAME_MAX_CHARS;
/// The largest body of a query or a save: JSON may write each byte of the SQL
/// as an escape of six (`\u000a`), and the field's name comes on top.
pub const MAX_BODY_BYTES: usize = 6 * MAX_SQL_BYTES + 1024;
/// An answer holds at most 2 MiB of rows (demo/dbt/editor/query.py).
const MAX_RESPONSE: usize = 4 << 20;

/// Why the service did not do what was asked.
#[derive(Debug, PartialEq, Eq)]
pub enum Failure {
    /// It refused, with its own status, code and reason.
    Refused {
        status: u16,
        code: String,
        detail: String,
    },
    /// No answer: a change may still have been made.
    Unavailable(String),
    /// An answer that is not the service's.
    Error(String),
}

/// The service's address: `http://HOST:PORT`, no path.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Editor(http1::Address);

impl Editor {
    pub fn parse(url: &str) -> Result<Self, String> {
        http1::Address::parse(url, "model editor").map(Self)
    }

    /// The tables that a saved model may read, with their columns.
    pub async fn tables(&self) -> Result<Bytes, Failure> {
        self.send(Method::GET, "/tables", String::new()).await
    }

    pub async fn models(&self) -> Result<Bytes, Failure> {
        self.send(Method::GET, "/models", String::new()).await
    }

    pub async fn query(&self, sql: &str) -> Result<Bytes, Failure> {
        self.send(Method::POST, "/query", json!({"sql": sql}).to_string())
            .await
    }

    /// Runs the SQL as a query and stores it as `model`.
    pub async fn save(&self, model: &ModelId, sql: &str) -> Result<Bytes, Failure> {
        let body = json!({"sql": sql}).to_string();
        self.send(Method::PUT, &model.path(), body).await
    }

    pub async fn delete(&self, model: &ModelId) -> Result<Bytes, Failure> {
        self.send(Method::DELETE, &model.path(), String::new())
            .await
    }

    async fn send(&self, method: Method, path: &str, body: String) -> Result<Bytes, Failure> {
        const LIMIT: Duration = http1::LONG_TIMEOUT;
        let answer = self
            .0
            .send_json(method, path, body, MAX_RESPONSE, LIMIT)
            .await
            .map_err(|e| match e {
                http1::Error::TooLarge => Failure::Error(format!("the model editor: {e}")),
                e => Failure::Unavailable(format!("the model editor: {e}")),
            })?;
        if answer.status == http1::OK {
            return Ok(answer.body);
        }
        Err(refusal(answer.status, &answer.body))
    }
}

fn refusal(status: u16, body: &[u8]) -> Failure {
    let error: Value = serde_json::from_slice(body).unwrap_or(Value::Null);
    match (error["code"].as_str(), error["detail"].as_str()) {
        (Some(code), Some(detail)) => Failure::Refused {
            status,
            code: code.to_owned(),
            detail: crate::runs::clean_text(detail),
        },
        _ => Failure::Error(format!("the model editor answered HTTP {status}")),
    }
}

/// The schemas that hold models; `bronze` holds loaded data only (ADR-0024).
pub const MODEL_SCHEMAS: [&str; 2] = ["silver", "gold"];

/// A model and its table: the schema and the name together, because the same
/// name may exist in both schemas. Shown as `schema.name`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ModelId {
    schema: String,
    name: String,
}

impl ModelId {
    /// `None` unless `schema` is one of `MODEL_SCHEMAS` and `name` is valid.
    pub fn new(schema: &str, name: &str) -> Option<Self> {
        (MODEL_SCHEMAS.contains(&schema) && valid_name(name)).then(|| Self {
            schema: schema.to_owned(),
            name: name.to_owned(),
        })
    }

    /// Reads `schema.name`.
    pub fn parse(full_name: &str) -> Option<Self> {
        let (schema, name) = full_name.split_once('.')?;
        Self::new(schema, name)
    }

    /// The model's asset in the pipeline: `[schema, name]`.
    pub fn asset_path(&self) -> (&str, &str) {
        (&self.schema, &self.name)
    }

    fn path(&self) -> String {
        format!("/models/{}/{}", self.schema, self.name)
    }
}

impl std::fmt::Display for ModelId {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}.{}", self.schema, self.name)
    }
}

/// A model's name: a lower-case letter, then lower-case letters, digits and
/// `_`.
fn valid_name(name: &str) -> bool {
    name.len() <= MAX_NAME_CHARS
        && name.starts_with(|c: char| c.is_ascii_lowercase())
        && name
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_')
}
