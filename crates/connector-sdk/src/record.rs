//! The extractors' output: resources and relations, each with provenance,
//! written as sorted JSON Lines (ADR-0014 points 4, 5 and 7).

use crate::time::Timestamp;
use morrow_glow_metadata_core::CanonicalKey;
use serde::{Serialize, Serializer};
use serde_json::Value;
use std::collections::BTreeMap;
use std::io::{self, Write};

/// Attributes of a record, written with sorted keys.
pub type Attributes = BTreeMap<String, Value>;

/// Where a record comes from: one artifact file as it was read.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize)]
pub struct Provenance {
    /// The file's name inside its directory (never a path on the host).
    pub artifact: String,
    /// SHA-256 of the file's bytes, lower-case hex.
    pub sha256: String,
    /// The schema the file declares (for dbt, `metadata.dbt_schema_version`).
    #[serde(skip_serializing_if = "Option::is_none")]
    pub schema_version: Option<String>,
    /// The tool that wrote the file and its version.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub tool: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub tool_version: Option<String>,
    #[serde(serialize_with = "display")]
    pub read_at: Timestamp,
}

/// A resource: what a source system has, identified by its canonical key.
#[derive(Clone, Debug, PartialEq)]
pub struct Resource {
    pub key: CanonicalKey,
    pub attributes: Attributes,
    pub provenance: Vec<Provenance>,
}

/// The kinds of relation that the extractors emit (ADR-0014 point 4).
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RelationKind {
    /// A dbt node reads another node.
    DependsOn,
    /// A dbt node writes its table.
    Materializes,
    /// A dlt pipeline writes a table.
    Writes,
    /// A dbt source names a table that something else writes.
    RefersTo,
    /// A job run ran a node or pipeline.
    Runs,
}

/// A table named by catalog, namespace and name, not yet linked to its
/// `physical-table` key: that link needs the table's Iceberg `table-uuid`,
/// which the Polaris collector (ADR-0008) reads. Until then a relation to it
/// is `unresolved`, never guessed (ADR-0014 point 5).
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize)]
pub struct TableLocator {
    /// The Polaris catalog; `None` if the source system's name for it has
    /// no known mapping.
    pub catalog: Option<String>,
    pub namespace: Vec<String>,
    pub name: String,
}

/// What a relation points to.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Target {
    Resource(CanonicalKey),
    Table(TableLocator),
}

impl Serialize for Target {
    fn serialize<S: Serializer>(&self, s: S) -> Result<S::Ok, S::Error> {
        #[derive(Serialize)]
        struct KeyTarget {
            key: String,
        }
        #[derive(Serialize)]
        struct TableTarget<'a> {
            table: &'a TableLocator,
            resolution: &'static str,
        }
        match self {
            Self::Resource(k) => KeyTarget { key: k.to_string() }.serialize(s),
            Self::Table(t) => TableTarget {
                table: t,
                resolution: "unresolved",
            }
            .serialize(s),
        }
    }
}

/// A relation between a resource and another resource or a table.
#[derive(Clone, Debug, PartialEq)]
pub struct Relation {
    pub kind: RelationKind,
    pub from: CanonicalKey,
    pub to: Target,
    pub attributes: Attributes,
    pub provenance: Vec<Provenance>,
}

/// Everything extracted from one artifact set.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Records {
    pub resources: Vec<Resource>,
    pub relations: Vec<Relation>,
}

#[derive(Serialize)]
struct ResourceLine<'a> {
    record: &'static str,
    kind: &'static str,
    key: String,
    attributes: &'a Attributes,
    provenance: &'a [Provenance],
}

#[derive(Serialize)]
struct RelationLine<'a> {
    record: &'static str,
    #[serde(rename = "type")]
    kind: RelationKind,
    from: String,
    to: &'a Target,
    attributes: &'a Attributes,
    provenance: &'a [Provenance],
}

fn display<T: std::fmt::Display, S: Serializer>(value: &T, s: S) -> Result<S::Ok, S::Error> {
    s.collect_str(value)
}

impl Records {
    /// The records as JSON Lines: resources sorted by key, then relations
    /// sorted by kind, source key and target. The same records give the same
    /// bytes.
    pub fn to_json_lines(&self) -> Vec<u8> {
        let mut resources: Vec<(String, &Resource)> = self
            .resources
            .iter()
            .map(|r| (r.key.to_string(), r))
            .collect();
        resources.sort_by(|a, b| a.0.cmp(&b.0));
        let mut lines: Vec<String> = Vec::new();
        for (key, r) in resources {
            let mut provenance = r.provenance.clone();
            provenance.sort();
            lines.push(json(&ResourceLine {
                record: "resource",
                kind: r.key.kind().name(),
                key,
                attributes: &r.attributes,
                provenance: &provenance,
            }));
        }
        let mut relations: Vec<(RelationKind, String, String, String)> = self
            .relations
            .iter()
            .map(|r| {
                let mut provenance = r.provenance.clone();
                provenance.sort();
                let line = json(&RelationLine {
                    record: "relation",
                    kind: r.kind,
                    from: r.from.to_string(),
                    to: &r.to,
                    attributes: &r.attributes,
                    provenance: &provenance,
                });
                (r.kind, r.from.to_string(), json(&r.to), line)
            })
            .collect();
        relations.sort();
        lines.extend(relations.into_iter().map(|(.., line)| line));
        let mut out = Vec::new();
        for line in lines {
            out.extend_from_slice(line.as_bytes());
            out.push(b'\n');
        }
        out
    }

    /// Writes [`Records::to_json_lines`] to `out` in one write.
    pub fn write_json_lines(&self, out: &mut impl Write) -> io::Result<()> {
        out.write_all(&self.to_json_lines())?;
        out.flush()
    }
}

/// Records hold only strings, numbers, booleans, nulls, arrays and maps with
/// string keys, which serialize without error.
fn json<T: Serialize>(value: &T) -> String {
    serde_json::to_string(value).unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;
    use morrow_glow_metadata_core::{Component, DltPipelineKey};
    use serde_json::json;

    fn key(name: &str) -> CanonicalKey {
        CanonicalKey::DltPipeline(DltPipelineKey {
            environment: Component::new("playground").unwrap(),
            pipeline: Component::new(name).unwrap(),
        })
    }

    fn prov(name: &str) -> Provenance {
        Provenance {
            artifact: name.into(),
            sha256: "00".into(),
            schema_version: None,
            tool: Some("t".into()),
            tool_version: None,
            read_at: Timestamp::parse("2026-12-13T12:00:00Z").unwrap(),
        }
    }

    #[test]
    fn lines_are_sorted_and_stable() {
        let attrs: Attributes = [
            ("z".to_string(), json!(1)),
            ("a".to_string(), json!({"y": 1, "b": [2]})),
        ]
        .into_iter()
        .collect();
        let table = TableLocator {
            catalog: Some("playground".into()),
            namespace: vec!["bronze".into()],
            name: "raw_orders".into(),
        };
        let mut records = Records {
            resources: vec![
                Resource {
                    key: key("b"),
                    attributes: attrs.clone(),
                    provenance: vec![prov("y"), prov("x")],
                },
                Resource {
                    key: key("a"),
                    attributes: Attributes::new(),
                    provenance: vec![],
                },
            ],
            relations: vec![
                Relation {
                    kind: RelationKind::Writes,
                    from: key("a"),
                    to: Target::Table(table),
                    attributes: Attributes::new(),
                    provenance: vec![],
                },
                Relation {
                    kind: RelationKind::DependsOn,
                    from: key("b"),
                    to: Target::Resource(key("a")),
                    attributes: Attributes::new(),
                    provenance: vec![],
                },
            ],
        };
        let text = String::from_utf8(records.to_json_lines()).unwrap();
        let expected = concat!(
            r#"{"record":"resource","kind":"dlt-pipeline","key":"dlt-pipeline:v1:playground/a","attributes":{},"provenance":[]}"#,
            "\n",
            r#"{"record":"resource","kind":"dlt-pipeline","key":"dlt-pipeline:v1:playground/b","attributes":{"a":{"b":[2],"y":1},"z":1},"provenance":[{"artifact":"x","sha256":"00","tool":"t","read_at":"2026-12-13T12:00:00Z"},{"artifact":"y","sha256":"00","tool":"t","read_at":"2026-12-13T12:00:00Z"}]}"#,
            "\n",
            r#"{"record":"relation","type":"depends_on","from":"dlt-pipeline:v1:playground/b","to":{"key":"dlt-pipeline:v1:playground/a"},"attributes":{},"provenance":[]}"#,
            "\n",
            r#"{"record":"relation","type":"writes","from":"dlt-pipeline:v1:playground/a","to":{"table":{"catalog":"playground","namespace":["bronze"],"name":"raw_orders"},"resolution":"unresolved"},"attributes":{},"provenance":[]}"#,
            "\n",
        );
        assert_eq!(text, expected);
        records.resources.reverse();
        records.relations.reverse();
        assert_eq!(
            String::from_utf8(records.to_json_lines()).unwrap(),
            expected
        );
    }
}
