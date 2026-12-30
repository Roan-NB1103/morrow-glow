//! dbt's `catalogs.yml`: which dbt database names a Polaris catalog.
//!
//! dbt names an Iceberg REST catalog by the name DuckDB attaches it under
//! (`lake` in the demo); Polaris knows it by its warehouse (`playground`).
//! No YAML crate is approved, so this module reads a strict subset of YAML
//! 1.2 that covers `catalogs.yml`:
//!
//! - block mappings and block sequences, indented with spaces;
//! - plain scalars, and quoted scalars without escapes (`"..."` without `\`
//!   or `"`, `'...'` without `'`);
//! - comments (`#` at the start of a line or after a space).
//!
//! Anything else is refused with `unsupported_yaml` rather than read in a way
//! that YAML would not: tabs, flow collections (`{}` `[]`), anchors and
//! aliases, tags, block scalars (`|` `>`), directives and document markers,
//! complex keys, plain scalars over several lines and quoted keys. A key
//! repeated in a mapping is refused with `duplicate_key`.

use morrow_glow_connector_sdk::{
    Artifact, ArtifactDir, ErrorCode, ExtractError, Provenance, Timestamp,
};
use std::collections::BTreeMap;
use std::path::Path;

/// The largest `catalogs.yml` read.
const MAX_BYTES: u64 = 1024 * 1024;
/// The deepest nesting of mappings and sequences read.
const MAX_DEPTH: usize = 32;

/// The dbt database names that `catalogs.yml` maps to Polaris catalogs.
#[derive(Debug, Clone)]
pub struct CatalogMap {
    /// dbt name (DuckDB attach name) → Polaris catalog (warehouse); `None`
    /// for a catalog that is not an Iceberg REST catalog with a warehouse.
    map: BTreeMap<String, Option<String>>,
    file_name: String,
    sha256: String,
}

impl CatalogMap {
    /// Reads `path` (normally `<dbt project>/catalogs.yml`).
    pub fn read(path: &Path) -> Result<Self, ExtractError> {
        let name = path.file_name().and_then(|n| n.to_str()).ok_or_else(|| {
            ExtractError::new(ErrorCode::NotFound, None, "catalogs file: no file name")
        })?;
        let parent = match path.parent() {
            Some(p) if !p.as_os_str().is_empty() => p,
            _ => Path::new("."),
        };
        let artifact = ArtifactDir::open(parent)?.read(name, MAX_BYTES)?;
        Self::from_artifact(&artifact)
    }

    pub fn from_artifact(artifact: &Artifact) -> Result<Self, ExtractError> {
        let err = |code, message: String| ExtractError::new(code, Some(&artifact.name), message);
        let doc = parse(&artifact.text)
            .map_err(|(code, line, message)| err(code, format!("line {line}: {message}")))?;
        let Node::Map(top) = doc else {
            return Err(err(
                ErrorCode::InvalidValue,
                "the document is not a mapping".into(),
            ));
        };
        let mut map = BTreeMap::new();
        let catalogs = match get(&top, "catalogs") {
            Some(Node::Seq(items)) => items,
            Some(Node::Null) | None => &Vec::new(),
            Some(_) => {
                return Err(err(
                    ErrorCode::InvalidValue,
                    "catalogs: not a sequence".into(),
                ));
            }
        };
        for (i, item) in catalogs.iter().enumerate() {
            let Node::Map(entry) = item else {
                return Err(err(
                    ErrorCode::InvalidValue,
                    format!("catalogs[{i}]: not a mapping"),
                ));
            };
            let Some(Node::Scalar(name)) = get(entry, "name") else {
                return Err(err(
                    ErrorCode::InvalidValue,
                    format!("catalogs[{i}]: no name"),
                ));
            };
            let is_rest =
                matches!(get(entry, "type"), Some(Node::Scalar(t)) if t == "iceberg_rest");
            let warehouse = match path_get(entry, &["config", "duckdb", "warehouse"]) {
                Some(Node::Scalar(w)) if is_rest && !w.is_empty() => Some(w.clone()),
                _ => None,
            };
            if map.insert(name.clone(), warehouse).is_some() {
                return Err(err(
                    ErrorCode::DuplicateKey,
                    format!("catalogs: the name {name:?} appears twice"),
                ));
            }
        }
        Ok(Self {
            map,
            file_name: artifact.name.clone(),
            sha256: artifact.sha256.clone(),
        })
    }

    /// The Polaris catalog of a dbt database name, if `catalogs.yml` maps it.
    pub fn catalog_of(&self, dbt_database: &str) -> Option<&str> {
        self.map.get(dbt_database).and_then(|w| w.as_deref())
    }

    pub fn provenance(&self, read_at: Timestamp) -> Provenance {
        Provenance {
            artifact: self.file_name.clone(),
            sha256: self.sha256.clone(),
            schema_version: None,
            tool: None,
            tool_version: None,
            read_at,
        }
    }
}

/// A YAML node of the subset.
#[derive(Debug, Clone, PartialEq, Eq)]
enum Node {
    Null,
    Scalar(String),
    Seq(Vec<Node>),
    Map(Vec<(String, Node)>),
}

fn get<'a>(map: &'a [(String, Node)], key: &str) -> Option<&'a Node> {
    map.iter().find(|(k, _)| k == key).map(|(_, v)| v)
}

fn path_get<'a>(map: &'a [(String, Node)], path: &[&str]) -> Option<&'a Node> {
    let (first, rest) = path.split_first()?;
    let node = get(map, first)?;
    match (rest.is_empty(), node) {
        (true, n) => Some(n),
        (false, Node::Map(m)) => path_get(m, rest),
        _ => None,
    }
}

/// A line without its comment: its 1-based number, its indentation and its
/// content (no leading or trailing spaces).
#[derive(Debug, Clone)]
struct Line {
    no: usize,
    indent: usize,
    text: String,
}

type ParseError = (ErrorCode, usize, String);

fn unsupported(no: usize, what: &str) -> ParseError {
    (ErrorCode::UnsupportedYaml, no, what.to_string())
}

fn parse(text: &str) -> Result<Node, ParseError> {
    let lines = lines(text)?;
    if lines.is_empty() {
        return Ok(Node::Null);
    }
    let mut parser = Parser { lines, pos: 0 };
    let indent = parser.lines[0].indent;
    if indent != 0 {
        return Err(unsupported(
            parser.lines[0].no,
            "the first line is indented",
        ));
    }
    let node = parser.block(0, 0)?;
    if let Some(line) = parser.lines.get(parser.pos) {
        return Err(unsupported(
            line.no,
            "indentation does not match an open block",
        ));
    }
    Ok(node)
}

/// Splits the text into lines, drops comments and blank lines, and splits a
/// sequence entry with content (`- a: b`) into the entry (`-`) and its
/// content on a line of its own, indented where the content starts.
fn lines(text: &str) -> Result<Vec<Line>, ParseError> {
    let mut out = Vec::new();
    for (i, raw) in text.split('\n').enumerate() {
        let no = i + 1;
        let raw = raw.strip_suffix('\r').unwrap_or(raw);
        if raw.contains(['\t', '\r', '\u{feff}']) {
            return Err(unsupported(no, "tab, carriage return or byte order mark"));
        }
        if raw.chars().any(|c| c.is_control()) {
            return Err(unsupported(no, "control character"));
        }
        // A comment starts at '#' at the start of the line or after a space.
        // A quoted scalar that contains " #" is therefore cut and refused
        // below as unterminated, never misread.
        let mut content = raw;
        let bytes = raw.as_bytes();
        for (j, &b) in bytes.iter().enumerate() {
            if b == b'#' && (j == 0 || bytes[j - 1] == b' ') {
                content = &raw[..j];
                break;
            }
        }
        let content = content.trim_end_matches(' ');
        let indent = content.len() - content.trim_start_matches(' ').len();
        let mut text = &content[indent..];
        if text.is_empty() {
            continue;
        }
        if text.starts_with('%') || text.starts_with("---") || text.starts_with("...") {
            return Err(unsupported(no, "directives and document markers"));
        }
        let mut indent = indent;
        // "- - a" and "- a: b": one line per sequence entry marker.
        while let Some(rest) = text.strip_prefix('-') {
            if !(rest.is_empty() || rest.starts_with(' ')) {
                break;
            }
            out.push(Line {
                no,
                indent,
                text: "-".into(),
            });
            let after = rest.trim_start_matches(' ');
            if after.is_empty() {
                text = after;
                break;
            }
            indent += 1 + (rest.len() - after.len());
            text = after;
        }
        if !text.is_empty() {
            out.push(Line {
                no,
                indent,
                text: text.to_string(),
            });
        }
    }
    Ok(out)
}

struct Parser {
    lines: Vec<Line>,
    pos: usize,
}

impl Parser {
    /// The block that starts at the current line, which has `indent`.
    fn block(&mut self, indent: usize, depth: usize) -> Result<Node, ParseError> {
        let line = self.lines[self.pos].clone();
        if depth > MAX_DEPTH {
            return Err(unsupported(line.no, "nesting deeper than 32 levels"));
        }
        if line.text == "-" {
            self.seq(indent, depth)
        } else if split_key(&line.text).is_some() {
            self.map(indent, depth)
        } else {
            // A scalar on its own: it must not continue on the next lines.
            self.pos += 1;
            if let Some(next) = self.lines.get(self.pos)
                && next.indent > indent
            {
                return Err(unsupported(next.no, "a plain scalar over several lines"));
            }
            scalar(&line.text, line.no)
        }
    }

    /// The child block of an entry at `indent` that has no inline value:
    /// lines indented further, or (for a mapping value) a sequence at the
    /// same indentation; else null.
    fn child(
        &mut self,
        indent: usize,
        seq_same_indent: bool,
        depth: usize,
    ) -> Result<Node, ParseError> {
        match self.lines.get(self.pos) {
            Some(next) if next.indent > indent => {
                let child_indent = next.indent;
                self.block(child_indent, depth + 1)
            }
            Some(next) if seq_same_indent && next.indent == indent && next.text == "-" => {
                self.seq(indent, depth + 1)
            }
            _ => Ok(Node::Null),
        }
    }

    fn seq(&mut self, indent: usize, depth: usize) -> Result<Node, ParseError> {
        let mut items = Vec::new();
        while let Some(line) = self.lines.get(self.pos) {
            if line.indent < indent {
                break;
            }
            if line.indent > indent || line.text != "-" {
                return Err(unsupported(
                    line.no,
                    "a sequence entry expected at this indentation",
                ));
            }
            self.pos += 1;
            items.push(self.child(indent, false, depth)?);
        }
        Ok(Node::Seq(items))
    }

    fn map(&mut self, indent: usize, depth: usize) -> Result<Node, ParseError> {
        let mut entries: Vec<(String, Node)> = Vec::new();
        while let Some(line) = self.lines.get(self.pos).cloned() {
            if line.indent < indent {
                break;
            }
            // A sequence at the mapping's indentation belongs to the previous
            // key and is read by `child`; anything else here is an error.
            let Some((key, value)) = (line.indent == indent)
                .then(|| split_key(&line.text))
                .flatten()
            else {
                return Err(unsupported(
                    line.no,
                    "a mapping entry expected at this indentation",
                ));
            };
            let key = plain_key(key, line.no)?;
            if entries.iter().any(|(k, _)| *k == key) {
                return Err((
                    ErrorCode::DuplicateKey,
                    line.no,
                    format!("key {key:?} repeated"),
                ));
            }
            self.pos += 1;
            let node = if value.is_empty() {
                self.child(indent, true, depth)?
            } else {
                if let Some(next) = self.lines.get(self.pos)
                    && next.indent > indent
                {
                    return Err(unsupported(next.no, "a plain scalar over several lines"));
                }
                scalar(value, line.no)?
            };
            entries.push((key, node));
        }
        Ok(Node::Map(entries))
    }
}

/// `key: value` or `key:` → (key, value). The key is everything before the
/// first `: ` (or a final `:`).
fn split_key(text: &str) -> Option<(&str, &str)> {
    if let Some(i) = text.find(": ") {
        return Some((&text[..i], text[i + 2..].trim_start_matches(' ')));
    }
    text.strip_suffix(':').map(|k| (k, ""))
}

fn plain_key(key: &str, no: usize) -> Result<String, ParseError> {
    let ok = !key.is_empty()
        && key
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b'.'));
    if ok {
        Ok(key.to_string())
    } else {
        Err(unsupported(
            no,
            "a key other than letters, digits, '_', '-' and '.'",
        ))
    }
}

fn scalar(text: &str, no: usize) -> Result<Node, ParseError> {
    let quoted = |q: char| -> Result<Node, ParseError> {
        let inner = text
            .strip_prefix(q)
            .and_then(|t| t.strip_suffix(q))
            .filter(|_| text.len() >= 2)
            .ok_or_else(|| unsupported(no, "an unterminated quoted scalar"))?;
        if inner.contains(q) || inner.contains('\\') {
            return Err(unsupported(no, "escapes or quotes inside a quoted scalar"));
        }
        Ok(Node::Scalar(inner.to_string()))
    };
    match text.chars().next() {
        Some('"') => quoted('"'),
        Some('\'') => quoted('\''),
        Some('&' | '*' | '!' | '|' | '>' | '{' | '}' | '[' | ']' | '%' | '@' | '`' | '?' | ',') => {
            Err(unsupported(
                no,
                "anchors, aliases, tags, block scalars, flow collections and reserved indicators",
            ))
        }
        _ if text.contains(": ") || text.ends_with(':') => {
            Err(unsupported(no, "': ' inside a plain scalar"))
        }
        // YAML 1.2 core schema: these plain scalars are null.
        _ if matches!(text, "~" | "null" | "Null" | "NULL") => Ok(Node::Null),
        _ => Ok(Node::Scalar(text.to_string())),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn s(v: &str) -> Node {
        Node::Scalar(v.into())
    }

    fn m(entries: Vec<(&str, Node)>) -> Node {
        Node::Map(
            entries
                .into_iter()
                .map(|(k, v)| (k.to_string(), v))
                .collect(),
        )
    }

    fn artifact(text: &str) -> Artifact {
        Artifact {
            name: "catalogs.yml".into(),
            text: text.into(),
            sha256: "x".into(),
        }
    }

    #[test]
    fn the_demo_file() {
        let text = std::fs::read_to_string(concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/../../demo/dbt/catalogs.yml"
        ))
        .unwrap();
        let doc = parse(&text).unwrap();
        assert_eq!(
            doc,
            m(vec![(
                "catalogs",
                Node::Seq(vec![m(vec![
                    ("name", s("lake")),
                    ("type", s("iceberg_rest")),
                    ("table_format", s("iceberg")),
                    (
                        "config",
                        m(vec![(
                            "duckdb",
                            m(vec![
                                (
                                    "endpoint",
                                    s(
                                        "http://polaris:@MG_POLARIS_CATALOG_CONTAINER_PORT@/api/catalog"
                                    )
                                ),
                                ("warehouse", s("playground")),
                                ("secret", s("polaris")),
                                ("authorization_type", s("OAUTH2")),
                                ("access_delegation_mode", s("NONE")),
                            ])
                        )])
                    ),
                ])])
            )])
        );
        let map = CatalogMap::from_artifact(&artifact(&text)).unwrap();
        assert_eq!(map.catalog_of("lake"), Some("playground"));
        assert_eq!(map.catalog_of("memory"), None);
    }

    #[test]
    fn other_layouts_of_the_subset() {
        let text = "\
# leading comment
catalogs:   # trailing comment
- name: 'lake'
  type: \"iceberg_rest\"
  config:
    duckdb:
      warehouse: wh#1
-   name: other
    type: glue
    config: {}x
";
        // `{}x` starts with a flow indicator: refused.
        assert_eq!(parse(text).unwrap_err().0, ErrorCode::UnsupportedYaml);
        let text = text.replace("    config: {}x\n", "");
        let map = CatalogMap::from_artifact(&artifact(&text)).unwrap();
        assert_eq!(map.catalog_of("lake"), Some("wh#1"));
        assert_eq!(map.catalog_of("other"), None);
        assert_eq!(
            parse("a:\n  - - x\n    - y\n  - z\nb: ~\n").unwrap(),
            m(vec![
                (
                    "a",
                    Node::Seq(vec![Node::Seq(vec![s("x"), s("y")]), s("z")])
                ),
                ("b", Node::Null),
            ])
        );
        assert_eq!(parse("").unwrap(), Node::Null);
        assert_eq!(parse("# only a comment\n\n").unwrap(), Node::Null);
        assert_eq!(
            parse("a:\nb: 1\r\n").unwrap(),
            m(vec![("a", Node::Null), ("b", s("1"))])
        );
        assert_eq!(
            parse("a: 'null'\nb: null\n").unwrap(),
            m(vec![("a", s("null")), ("b", Node::Null)])
        );
        let text = "catalogs:\n  - name: lake\n    type: iceberg_rest\n    config:\n      duckdb:\n        warehouse: ~\n";
        assert_eq!(
            CatalogMap::from_artifact(&artifact(text))
                .unwrap()
                .catalog_of("lake"),
            None
        );
    }

    #[test]
    fn features_outside_the_subset_are_refused() {
        for text in [
            "a:\n\tb: 1\n",
            "a: [1, 2]\n",
            "a: {b: 1}\n",
            "a: &x 1\nb: *x\n",
            "a: !!str 1\n",
            "a: |\n  text\n",
            "a: >\n  text\n",
            "%YAML 1.2\n---\na: 1\n",
            "a: 1\n%TAG ! x\n",
            "---\na: 1\n",
            "a: 1\n...\n",
            "? a\n: 1\n",
            "\"a\": 1\n",
            "a: \"x \\\" y\"\n",
            "a: 'it''s'\n",
            "a: \"x #y\"\n",
            "a: \"open\n",
            "a: b: c\n",
            "a: one\n  two\n",
            "a:\n  b: 1\n c: 2\n",
            "a:\n  - 1\n  b: 2\n",
            "  a: 1\n",
            "a:\n- 1\n-x\n",
            "a: x\u{7}\n",
            "\u{feff}a: 1\n",
        ] {
            let e = parse(text).unwrap_err();
            assert_eq!(e.0, ErrorCode::UnsupportedYaml, "{text:?}: {e:?}");
        }
        assert_eq!(
            parse("a: 1\na: 2\n").unwrap_err().0,
            ErrorCode::DuplicateKey
        );
        let deep: String = (0..40)
            .map(|i| format!("{}k{i}:\n", " ".repeat(i)))
            .collect();
        assert_eq!(parse(&deep).unwrap_err().0, ErrorCode::UnsupportedYaml);
    }

    #[test]
    fn catalog_entries_are_checked() {
        let dup = "catalogs:\n  - name: lake\n  - name: lake\n";
        assert_eq!(
            CatalogMap::from_artifact(&artifact(dup)).unwrap_err().code,
            ErrorCode::DuplicateKey
        );
        for text in [
            "- a\n",
            "catalogs: x\n",
            "catalogs:\n  - x\n",
            "catalogs:\n  - type: glue\n",
        ] {
            assert_eq!(
                CatalogMap::from_artifact(&artifact(text)).unwrap_err().code,
                ErrorCode::InvalidValue,
                "{text:?}"
            );
        }
        // A REST catalog without a warehouse, or a warehouse of another type,
        // maps to no Polaris catalog.
        let text = "catalogs:\n  - name: a\n    type: iceberg_rest\n  - name: b\n    type: glue\n    config:\n      duckdb:\n        warehouse: w\n";
        let map = CatalogMap::from_artifact(&artifact(text)).unwrap();
        assert_eq!((map.catalog_of("a"), map.catalog_of("b")), (None, None));
    }
}
