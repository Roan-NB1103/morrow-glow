//! Structured errors: a stable code, the artifact concerned and a message.

use serde::Serialize;
use std::fmt;

/// Why an artifact set was refused. The codes are part of the extractors'
/// interface (their JSON form is `snake_case`).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ErrorCode {
    /// The file could not be read.
    Io,
    /// A required file is missing.
    NotFound,
    /// The path is not a regular file (or the directory is not a directory).
    NotAFile,
    /// The path leads out of the artifacts directory (a symbolic link or `..`).
    OutsideDirectory,
    /// The file is larger than the limit.
    TooLarge,
    /// The file is not valid UTF-8.
    NotUtf8,
    /// The file is not valid JSON, or not the structure the schema describes.
    InvalidJson,
    /// A JSON object or YAML mapping repeats a key.
    DuplicateKey,
    /// The artifact declares a schema version that the extractor does not read.
    SchemaVersion,
    /// Two artifacts of one set do not belong together.
    Inconsistent,
    /// A value cannot be used, for example as a part of a canonical key.
    InvalidValue,
    /// A YAML file uses a feature outside the subset that the extractor reads.
    UnsupportedYaml,
}

/// An error that stops an extraction. Nothing is written as extracted when
/// one occurs.
#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct ExtractError {
    pub code: ErrorCode,
    /// The artifact's file name, if the error concerns one.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub artifact: Option<String>,
    pub message: String,
}

impl ExtractError {
    pub fn new(code: ErrorCode, artifact: Option<&str>, message: impl Into<String>) -> Self {
        Self {
            code,
            artifact: artifact.map(str::to_owned),
            message: message.into(),
        }
    }

    /// The error as one line of JSON: `{"error":{...}}`.
    pub fn to_json_line(&self) -> String {
        #[derive(Serialize)]
        struct Wrapper<'a> {
            error: &'a ExtractError,
        }
        // Serializing a struct of strings and a unit enum cannot fail.
        serde_json::to_string(&Wrapper { error: self }).unwrap_or_default()
    }
}

impl fmt::Display for ExtractError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match &self.artifact {
            Some(a) => write!(f, "{a}: {}", self.message),
            None => f.write_str(&self.message),
        }
    }
}

impl std::error::Error for ExtractError {}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn json_form() {
        let e = ExtractError::new(
            ErrorCode::SchemaVersion,
            Some("manifest.json"),
            "schema \"v13\" is not read",
        );
        assert_eq!(
            e.to_json_line(),
            r#"{"error":{"code":"schema_version","artifact":"manifest.json","message":"schema \"v13\" is not read"}}"#
        );
        let e = ExtractError::new(ErrorCode::Io, None, "x");
        assert_eq!(e.to_json_line(), r#"{"error":{"code":"io","message":"x"}}"#);
    }
}
