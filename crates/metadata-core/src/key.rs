//! Canonical keys: the identity of a resource in its source system.
//!
//! Text form: `<kind name>:v1:<path>`, where the path lists the native
//! identifiers from the outside in, separated by `/`:
//!
//! | Kind | Path |
//! |---|---|
//! | `catalog` | `<environment>/<connector>/<catalog>` |
//! | `namespace` | catalog path, then `/<level>.<level>…` |
//! | `physical-table` | namespace path, then `/<Iceberg table-uuid>` |
//! | `column` | table path, then `/<Iceberg field-id>` |
//! | `table-version` | table path, then `/<Iceberg snapshot-id>` |
//! | `dbt-model` | `<environment>/<dbt project name>/<unique_id>` |
//! | `dlt-pipeline` | `<environment>/<pipeline name>` |
//! | `job-run` | `<environment>/<system>/<run id>`, with `<system>` one of `dagster`, `dbt` and `dlt`; for `dlt` the run ID is `<pipeline name>/<load id>` |
//!
//! Names are percent-encoded: every byte of their UTF-8 form other than
//! `A–Z a–z 0–9 _ -` is written as `%` and two upper-case hex digits. So `/`,
//! `.` and `:` inside a name cannot be confused with separators, and each key
//! has exactly one spelling: decoding refuses lower-case hex and bytes encoded
//! without need. Names are kept as they are, including their case: Polaris
//! treats `Demo` and `demo` as two namespaces.
//!
//! The other kinds of [`ResourceKind`] get their key formats with the
//! connectors that observe them (ADR-0007). `dbt-model`, `dlt-pipeline` and
//! `job-run` came with the dbt and dlt extractors (ADR-0014).

use crate::{ResourceKind, Uuid, UuidError};
use std::fmt;
use std::str::FromStr;

/// Version tag of the key format.
const FORMAT: &str = "v1";
/// Longest accepted name, in bytes of UTF-8 (before encoding).
const MAX_COMPONENT_BYTES: usize = 1024;

/// Why a canonical key or one of its parts was refused.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum KeyError {
    /// A name is empty.
    EmptyComponent,
    /// A name is longer than 1024 bytes.
    ComponentTooLong,
    /// A name contains a control character (U+0000–U+001F, U+007F–U+009F).
    /// Polaris uses U+001F to separate namespace levels in URLs.
    ControlCharacter,
    /// A namespace without levels.
    EmptyNamespace,
    /// A name is not in canonical percent-encoding.
    Encoding,
    /// A decoded name is not valid UTF-8.
    Utf8,
    /// Not `<kind name>:v1:<path>` with the right number of path parts.
    Format,
    /// The kind is unknown or has no key format yet.
    Kind(String),
    /// Another key format version than `v1`.
    FormatVersion(String),
    /// An Iceberg field ID must be a positive 32-bit integer in decimal
    /// without leading zeros.
    FieldId,
    /// An Iceberg snapshot ID must be a non-negative 64-bit integer in decimal
    /// without leading zeros (`-1` means "no snapshot" in table metadata).
    SnapshotId,
    /// The table UUID is not a UUID in canonical form.
    TableUuid(UuidError),
    /// A job run's system is not `dagster`, `dbt` or `dlt`.
    RunSystem(String),
}

impl fmt::Display for KeyError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::EmptyComponent => f.write_str("a name in the key is empty"),
            Self::ComponentTooLong => write!(
                f,
                "a name in the key is longer than {MAX_COMPONENT_BYTES} bytes"
            ),
            Self::ControlCharacter => f.write_str("a name in the key contains a control character"),
            Self::EmptyNamespace => f.write_str("a namespace needs at least one level"),
            Self::Encoding => f.write_str("a name in the key is not in canonical percent-encoding"),
            Self::Utf8 => f.write_str("a name in the key is not valid UTF-8"),
            Self::Format => f.write_str("not '<kind>:v1:<path>' with the path parts of that kind"),
            Self::Kind(k) => write!(f, "unknown kind or kind without a key format: {k:?}"),
            Self::FormatVersion(v) => write!(f, "unsupported key format version {v:?}"),
            Self::FieldId => {
                f.write_str("field ID must be a positive integer without leading zeros")
            }
            Self::SnapshotId => {
                f.write_str("snapshot ID must be a non-negative integer without leading zeros")
            }
            Self::TableUuid(e) => write!(f, "table UUID: {e}"),
            Self::RunSystem(s) => write!(f, "unknown job run system {s:?}"),
        }
    }
}

impl std::error::Error for KeyError {}

/// A native name inside a key: an environment, connector, catalog or
/// namespace level. Non-empty, at most 1024 bytes, no control characters.
#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Component(String);

impl Component {
    pub fn new(name: impl Into<String>) -> Result<Self, KeyError> {
        let name = name.into();
        if name.is_empty() {
            return Err(KeyError::EmptyComponent);
        }
        if name.len() > MAX_COMPONENT_BYTES {
            return Err(KeyError::ComponentTooLong);
        }
        if name.chars().any(char::is_control) {
            return Err(KeyError::ControlCharacter);
        }
        Ok(Self(name))
    }

    pub fn as_str(&self) -> &str {
        &self.0
    }

    fn encode(&self, out: &mut String) {
        for &b in self.0.as_bytes() {
            if is_kept(b) {
                out.push(char::from(b));
            } else {
                const HEX: &[u8; 16] = b"0123456789ABCDEF";
                out.push('%');
                out.push(char::from(HEX[usize::from(b >> NIBBLE_BITS)]));
                out.push(char::from(HEX[usize::from(b & 0x0F)]));
            }
        }
    }

    fn decode(text: &str) -> Result<Self, KeyError> {
        let b = text.as_bytes();
        let mut out = Vec::with_capacity(b.len());
        let mut i = 0;
        while i < b.len() {
            match b[i] {
                c if is_kept(c) => {
                    out.push(c);
                    i += 1;
                }
                b'%' if i + PERCENT_ESCAPE_BYTES <= b.len() => {
                    let byte = (upper_hex(b[i + 1])? << NIBBLE_BITS) | upper_hex(b[i + 2])?;
                    if is_kept(byte) {
                        return Err(KeyError::Encoding);
                    }
                    out.push(byte);
                    i += PERCENT_ESCAPE_BYTES;
                }
                _ => return Err(KeyError::Encoding),
            }
        }
        Self::new(String::from_utf8(out).map_err(|_| KeyError::Utf8)?)
    }
}

impl fmt::Display for Component {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

/// `%` and two hex digits for an encoded byte, four bits per digit.
const PERCENT_ESCAPE_BYTES: usize = "%XX".len();
const NIBBLE_BITS: u32 = 4;
/// Path parts of a catalog key (environment, connector, catalog); each kind
/// below it adds one (namespace, table uuid, field or snapshot id), as the
/// table at the top of this file lists them.
const CATALOG_PARTS: usize = 3;
const NAMESPACE_PARTS: usize = CATALOG_PARTS + 1;
const TABLE_PARTS: usize = NAMESPACE_PARTS + 1;

/// Bytes written as they are in a key.
fn is_kept(b: u8) -> bool {
    b.is_ascii_alphanumeric() || b == b'_' || b == b'-'
}

fn upper_hex(c: u8) -> Result<u8, KeyError> {
    match c {
        b'0'..=b'9' => Ok(c - b'0'),
        b'A'..=b'F' => Ok(c - b'A' + 0xA),
        _ => Err(KeyError::Encoding),
    }
}

/// A catalog: the deployment's environment (the Playground's is
/// `playground`), the connector instance that reads it (for example
/// `polaris`) and the catalog's name in that system.
#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct CatalogKey {
    pub environment: Component,
    pub connector: Component,
    pub catalog: Component,
}

/// A namespace: its catalog and its levels, outermost first.
#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct NamespaceKey {
    catalog: CatalogKey,
    levels: Vec<Component>,
}

impl NamespaceKey {
    pub fn new(catalog: CatalogKey, levels: Vec<Component>) -> Result<Self, KeyError> {
        if levels.is_empty() {
            return Err(KeyError::EmptyNamespace);
        }
        Ok(Self { catalog, levels })
    }

    pub fn catalog(&self) -> &CatalogKey {
        &self.catalog
    }

    pub fn levels(&self) -> &[Component] {
        &self.levels
    }
}

/// A physical (Iceberg) table: its namespace and the `table-uuid` from its
/// metadata. The table's name is not part of it: a rename keeps the key; a
/// table dropped and created again under the same name gets a new
/// `table-uuid` and so a new key.
#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct TableKey {
    pub namespace: NamespaceKey,
    pub table_uuid: Uuid,
}

/// A column: its table and its Iceberg field ID, which survives renames and
/// reordering of the column.
#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct ColumnKey {
    table: TableKey,
    field_id: i32,
}

impl ColumnKey {
    pub fn new(table: TableKey, field_id: i32) -> Result<Self, KeyError> {
        if field_id <= 0 {
            return Err(KeyError::FieldId);
        }
        Ok(Self { table, field_id })
    }

    pub fn table(&self) -> &TableKey {
        &self.table
    }

    pub fn field_id(&self) -> i32 {
        self.field_id
    }
}

/// A version of a table: its table and an Iceberg snapshot ID.
#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct TableVersionKey {
    table: TableKey,
    snapshot_id: i64,
}

impl TableVersionKey {
    pub fn new(table: TableKey, snapshot_id: i64) -> Result<Self, KeyError> {
        if snapshot_id < 0 {
            return Err(KeyError::SnapshotId);
        }
        Ok(Self { table, snapshot_id })
    }

    pub fn table(&self) -> &TableKey {
        &self.table
    }

    pub fn snapshot_id(&self) -> i64 {
        self.snapshot_id
    }
}

/// A node of a dbt project's graph: a model, seed, snapshot or source
/// (ADR-0014). Its `unique_id` (for example `model.mg_retail.orders`) is
/// unique within the project.
#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct DbtModelKey {
    pub environment: Component,
    pub project: Component,
    pub unique_id: Component,
}

/// A dlt pipeline, by its name.
#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct DltPipelineKey {
    pub environment: Component,
    pub pipeline: Component,
}

/// One run of a job, in the system that ran it.
#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct JobRunKey {
    pub environment: Component,
    pub run: RunId,
}

/// A run's identifier in its system.
#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum RunId {
    /// A Dagster run ID.
    Dagster(Component),
    /// A dbt invocation's `invocation_id`.
    Dbt(Component),
    /// A dlt load ID, which is unique only within its pipeline.
    Dlt {
        pipeline: Component,
        load_id: Component,
    },
}

impl RunId {
    /// The system's name in the key.
    pub fn system(&self) -> &'static str {
        match self {
            Self::Dagster(_) => "dagster",
            Self::Dbt(_) => "dbt",
            Self::Dlt { .. } => "dlt",
        }
    }
}

/// The canonical key of a resource, for the kinds that have a key format.
#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum CanonicalKey {
    Catalog(CatalogKey),
    Namespace(NamespaceKey),
    PhysicalTable(TableKey),
    Column(ColumnKey),
    TableVersion(TableVersionKey),
    DbtModel(DbtModelKey),
    DltPipeline(DltPipelineKey),
    JobRun(JobRunKey),
}

impl CanonicalKey {
    pub fn kind(&self) -> ResourceKind {
        match self {
            Self::Catalog(_) => ResourceKind::Catalog,
            Self::Namespace(_) => ResourceKind::Namespace,
            Self::PhysicalTable(_) => ResourceKind::PhysicalTable,
            Self::Column(_) => ResourceKind::Column,
            Self::TableVersion(_) => ResourceKind::TableVersion,
            Self::DbtModel(_) => ResourceKind::DbtModel,
            Self::DltPipeline(_) => ResourceKind::DltPipeline,
            Self::JobRun(_) => ResourceKind::JobRun,
        }
    }

    fn write_path(&self, out: &mut String) {
        fn catalog(k: &CatalogKey, out: &mut String) {
            k.environment.encode(out);
            out.push('/');
            k.connector.encode(out);
            out.push('/');
            k.catalog.encode(out);
        }
        fn namespace(k: &NamespaceKey, out: &mut String) {
            catalog(&k.catalog, out);
            out.push('/');
            for (i, level) in k.levels.iter().enumerate() {
                if i > 0 {
                    out.push('.');
                }
                level.encode(out);
            }
        }
        fn table(k: &TableKey, out: &mut String) {
            namespace(&k.namespace, out);
            out.push('/');
            out.push_str(&k.table_uuid.to_string());
        }
        match self {
            Self::Catalog(k) => catalog(k, out),
            Self::Namespace(k) => namespace(k, out),
            Self::PhysicalTable(k) => table(k, out),
            Self::Column(k) => {
                table(&k.table, out);
                out.push('/');
                out.push_str(&k.field_id.to_string());
            }
            Self::TableVersion(k) => {
                table(&k.table, out);
                out.push('/');
                out.push_str(&k.snapshot_id.to_string());
            }
            Self::DbtModel(k) => {
                for (i, c) in [&k.environment, &k.project, &k.unique_id]
                    .into_iter()
                    .enumerate()
                {
                    if i > 0 {
                        out.push('/');
                    }
                    c.encode(out);
                }
            }
            Self::DltPipeline(k) => {
                k.environment.encode(out);
                out.push('/');
                k.pipeline.encode(out);
            }
            Self::JobRun(k) => {
                k.environment.encode(out);
                out.push('/');
                out.push_str(k.run.system());
                match &k.run {
                    RunId::Dagster(id) | RunId::Dbt(id) => {
                        out.push('/');
                        id.encode(out);
                    }
                    RunId::Dlt { pipeline, load_id } => {
                        out.push('/');
                        pipeline.encode(out);
                        out.push('/');
                        load_id.encode(out);
                    }
                }
            }
        }
    }
}

impl fmt::Display for CanonicalKey {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let mut out = format!("{}:{FORMAT}:", self.kind().name());
        self.write_path(&mut out);
        f.write_str(&out)
    }
}

impl FromStr for CanonicalKey {
    type Err = KeyError;

    /// Parses the canonical spelling only.
    fn from_str(text: &str) -> Result<Self, Self::Err> {
        let (kind, rest) = text.split_once(':').ok_or(KeyError::Format)?;
        let (version, path) = rest.split_once(':').ok_or(KeyError::Format)?;
        let kind = ResourceKind::from_name(kind).ok_or_else(|| KeyError::Kind(kind.to_string()))?;
        if version != FORMAT {
            return Err(KeyError::FormatVersion(version.to_string()));
        }
        let parts: Vec<&str> = path.split('/').collect();
        match kind {
            ResourceKind::DbtModel => {
                let [environment, project, unique_id] = parts[..] else {
                    return Err(KeyError::Format);
                };
                return Ok(Self::DbtModel(DbtModelKey {
                    environment: Component::decode(environment)?,
                    project: Component::decode(project)?,
                    unique_id: Component::decode(unique_id)?,
                }));
            }
            ResourceKind::DltPipeline => {
                let [environment, pipeline] = parts[..] else {
                    return Err(KeyError::Format);
                };
                return Ok(Self::DltPipeline(DltPipelineKey {
                    environment: Component::decode(environment)?,
                    pipeline: Component::decode(pipeline)?,
                }));
            }
            ResourceKind::JobRun => {
                let run = match parts[..] {
                    [_, "dagster", id] => RunId::Dagster(Component::decode(id)?),
                    [_, "dbt", id] => RunId::Dbt(Component::decode(id)?),
                    [_, "dlt", pipeline, load_id] => RunId::Dlt {
                        pipeline: Component::decode(pipeline)?,
                        load_id: Component::decode(load_id)?,
                    },
                    [_, "dagster" | "dbt" | "dlt", ..] | [_] | [] => {
                        return Err(KeyError::Format);
                    }
                    [_, system, ..] => return Err(KeyError::RunSystem(system.to_string())),
                };
                return Ok(Self::JobRun(JobRunKey {
                    environment: Component::decode(parts[0])?,
                    run,
                }));
            }
            _ => {}
        }
        let wanted = match kind {
            ResourceKind::Catalog => CATALOG_PARTS,
            ResourceKind::Namespace => NAMESPACE_PARTS,
            ResourceKind::PhysicalTable => TABLE_PARTS,
            ResourceKind::Column | ResourceKind::TableVersion => TABLE_PARTS + 1,
            other => return Err(KeyError::Kind(other.name().to_string())),
        };
        if parts.len() != wanted {
            return Err(KeyError::Format);
        }
        let catalog = CatalogKey {
            environment: Component::decode(parts[0])?,
            connector: Component::decode(parts[1])?,
            catalog: Component::decode(parts[2])?,
        };
        if kind == ResourceKind::Catalog {
            return Ok(Self::Catalog(catalog));
        }
        let levels = parts[3]
            .split('.')
            .map(Component::decode)
            .collect::<Result<Vec<_>, _>>()?;
        let namespace = NamespaceKey::new(catalog, levels)?;
        if kind == ResourceKind::Namespace {
            return Ok(Self::Namespace(namespace));
        }
        let table = TableKey {
            namespace,
            table_uuid: Uuid::parse_canonical(parts[4]).map_err(KeyError::TableUuid)?,
        };
        match kind {
            ResourceKind::PhysicalTable => Ok(Self::PhysicalTable(table)),
            ResourceKind::Column => {
                let id = canonical_int::<i32>(parts[5]).ok_or(KeyError::FieldId)?;
                Ok(Self::Column(ColumnKey::new(table, id)?))
            }
            _ => {
                let id = canonical_int::<i64>(parts[5]).ok_or(KeyError::SnapshotId)?;
                Ok(Self::TableVersion(TableVersionKey::new(table, id)?))
            }
        }
    }
}

/// A decimal integer in its one canonical spelling (no sign, no leading zeros).
fn canonical_int<T: FromStr + ToString>(text: &str) -> Option<T> {
    let value: T = text.parse().ok()?;
    (value.to_string() == text).then_some(value)
}

#[cfg(test)]
mod tests {
    use super::*;

    const TABLE_UUID: &str = "2a986138-bc08-4996-a459-7c231a212055";

    fn c(name: &str) -> Component {
        Component::new(name).unwrap()
    }

    fn playground() -> CatalogKey {
        CatalogKey {
            environment: c("playground"),
            connector: c("polaris"),
            catalog: c("playground"),
        }
    }

    fn namespace(levels: &[&str]) -> NamespaceKey {
        NamespaceKey::new(playground(), levels.iter().map(|l| c(l)).collect()).unwrap()
    }

    fn events() -> TableKey {
        TableKey {
            namespace: namespace(&["demo"]),
            table_uuid: Uuid::parse(TABLE_UUID).unwrap(),
        }
    }

    fn round_trip(key: &CanonicalKey, text: &str) {
        assert_eq!(key.to_string(), text);
        assert_eq!(text.parse::<CanonicalKey>().as_ref(), Ok(key), "{text}");
    }

    #[test]
    fn keys_of_the_playground_demo_table() {
        round_trip(
            &CanonicalKey::Catalog(playground()),
            "catalog:v1:playground/polaris/playground",
        );
        round_trip(
            &CanonicalKey::Namespace(namespace(&["demo"])),
            "namespace:v1:playground/polaris/playground/demo",
        );
        round_trip(
            &CanonicalKey::PhysicalTable(events()),
            "physical-table:v1:playground/polaris/playground/demo/2a986138-bc08-4996-a459-7c231a212055",
        );
        round_trip(
            &CanonicalKey::Column(ColumnKey::new(events(), 2).unwrap()),
            "column:v1:playground/polaris/playground/demo/2a986138-bc08-4996-a459-7c231a212055/2",
        );
        round_trip(
            &CanonicalKey::TableVersion(
                TableVersionKey::new(events(), 5_480_197_046_317_393_811).unwrap(),
            ),
            "table-version:v1:playground/polaris/playground/demo/2a986138-bc08-4996-a459-7c231a212055/5480197046317393811",
        );
    }

    #[test]
    fn keys_of_dbt_nodes_dlt_pipelines_and_job_runs() {
        round_trip(
            &CanonicalKey::DbtModel(DbtModelKey {
                environment: c("playground"),
                project: c("mg_retail"),
                unique_id: c("model.mg_retail.orders"),
            }),
            "dbt-model:v1:playground/mg_retail/model%2Emg_retail%2Eorders",
        );
        round_trip(
            &CanonicalKey::DltPipeline(DltPipelineKey {
                environment: c("playground"),
                pipeline: c("synthetic_retail_bronze"),
            }),
            "dlt-pipeline:v1:playground/synthetic_retail_bronze",
        );
        let run = |run| {
            CanonicalKey::JobRun(JobRunKey {
                environment: c("playground"),
                run,
            })
        };
        round_trip(
            &run(RunId::Dagster(c("08b728aa-6011-44d1-ad1a-0aefb68279f7"))),
            "job-run:v1:playground/dagster/08b728aa-6011-44d1-ad1a-0aefb68279f7",
        );
        round_trip(
            &run(RunId::Dbt(c("01a26f6d-e3e2-729b-80f9-08a1f664d0de"))),
            "job-run:v1:playground/dbt/01a26f6d-e3e2-729b-80f9-08a1f664d0de",
        );
        round_trip(
            &run(RunId::Dlt {
                pipeline: c("synthetic_retail_bronze"),
                load_id: c("1765628601.4527864"),
            }),
            "job-run:v1:playground/dlt/synthetic_retail_bronze/1765628601%2E4527864",
        );
    }

    #[test]
    fn job_run_keys_need_a_known_system_and_its_parts() {
        let cases: &[(&str, KeyError)] = &[
            (
                "job-run:v1:playground/airflow/x",
                KeyError::RunSystem("airflow".into()),
            ),
            ("job-run:v1:playground/dbt", KeyError::Format),
            ("job-run:v1:playground/dbt/a/b", KeyError::Format),
            ("job-run:v1:playground/dagster/a/b", KeyError::Format),
            ("job-run:v1:playground/dlt/p", KeyError::Format),
            ("job-run:v1:playground/dlt/p/1/2", KeyError::Format),
            ("job-run:v1:playground", KeyError::Format),
            ("job-run:v1:playground/dbt/", KeyError::EmptyComponent),
            ("job-run:v1:/dbt/x", KeyError::EmptyComponent),
            ("dbt-model:v1:playground/mg_retail", KeyError::Format),
            (
                "dbt-model:v1:playground/mg_retail/model.x",
                KeyError::Encoding,
            ),
            ("dlt-pipeline:v1:playground/a/b", KeyError::Format),
            (
                "dlt-pipeline:v2:playground/a",
                KeyError::FormatVersion("v2".into()),
            ),
        ];
        for (text, error) in cases {
            assert_eq!(text.parse::<CanonicalKey>().as_ref(), Err(error), "{text}");
        }
    }

    #[test]
    fn a_dot_in_a_level_differs_from_two_levels() {
        let one = CanonicalKey::Namespace(namespace(&["a.b"]));
        let two = CanonicalKey::Namespace(namespace(&["a", "b"]));
        round_trip(&one, "namespace:v1:playground/polaris/playground/a%2Eb");
        round_trip(&two, "namespace:v1:playground/polaris/playground/a.b");
        assert_ne!(one, two);
    }

    #[test]
    fn names_keep_their_case() {
        let upper = CanonicalKey::Namespace(namespace(&["Demo"]));
        let lower = CanonicalKey::Namespace(namespace(&["demo"]));
        assert_ne!(upper.to_string(), lower.to_string());
    }

    #[test]
    fn separators_and_non_ascii_names_are_encoded_and_decoded() {
        for name in [
            "a/b", "a:b", "a%b", "a b", "a~b", "a.b.", "売上", "naïve", "x\u{a0}y", "-_-",
        ] {
            let key = CanonicalKey::Namespace(namespace(&[name]));
            let text = key.to_string();
            let path = text.rsplit('/').next().unwrap();
            assert!(
                path.bytes()
                    .all(|b| is_kept(b) || b == b'%' || b.is_ascii_hexdigit()),
                "{text}"
            );
            assert_eq!(text.parse::<CanonicalKey>(), Ok(key), "{name:?}");
        }
        assert_eq!(
            CanonicalKey::Namespace(namespace(&["売上"])).to_string(),
            "namespace:v1:playground/polaris/playground/%E5%A3%B2%E4%B8%8A"
        );
    }

    #[test]
    fn the_table_uuid_is_written_in_lower_case() {
        let key = TableKey {
            namespace: namespace(&["demo"]),
            table_uuid: Uuid::parse(&TABLE_UUID.to_uppercase()).unwrap(),
        };
        assert_eq!(
            CanonicalKey::PhysicalTable(key),
            CanonicalKey::PhysicalTable(events())
        );
    }

    #[test]
    fn components_refuse_empty_long_and_control_names() {
        assert_eq!(Component::new(""), Err(KeyError::EmptyComponent));
        assert_eq!(
            Component::new("a".repeat(1025)),
            Err(KeyError::ComponentTooLong)
        );
        assert!(Component::new("a".repeat(1024)).is_ok());
        assert_eq!(Component::new("a\u{1f}b"), Err(KeyError::ControlCharacter));
        assert_eq!(Component::new("a\nb"), Err(KeyError::ControlCharacter));
        assert_eq!(Component::new("a\u{85}b"), Err(KeyError::ControlCharacter));
        assert_eq!(
            NamespaceKey::new(playground(), vec![]),
            Err(KeyError::EmptyNamespace)
        );
    }

    #[test]
    fn ids_out_of_range_are_refused() {
        assert_eq!(ColumnKey::new(events(), 0), Err(KeyError::FieldId));
        assert_eq!(ColumnKey::new(events(), -1), Err(KeyError::FieldId));
        assert_eq!(
            TableVersionKey::new(events(), -1),
            Err(KeyError::SnapshotId)
        );
        assert!(TableVersionKey::new(events(), 0).is_ok());
        assert!(ColumnKey::new(events(), i32::MAX).is_ok());
    }

    #[test]
    fn only_the_canonical_spelling_parses() {
        let base = "physical-table:v1:playground/polaris/playground";
        let cases: &[(&str, KeyError)] = &[
            (
                "namespace:v1:playground/polaris/playground/a%2eb",
                KeyError::Encoding,
            ),
            (
                "namespace:v1:playground/polaris/playground/%41",
                KeyError::Encoding,
            ),
            (
                "namespace:v1:playground/polaris/playground/a%2",
                KeyError::Encoding,
            ),
            (
                "namespace:v1:playground/polaris/playground/a%",
                KeyError::Encoding,
            ),
            (
                "namespace:v1:playground/polaris/playground/a b",
                KeyError::Encoding,
            ),
            (
                "namespace:v1:playground/polaris/playground/a:b",
                KeyError::Encoding,
            ),
            (
                "namespace:v1:playground/polaris/playground/%FF",
                KeyError::Utf8,
            ),
            (
                "namespace:v1:playground/polaris/playground/%1F",
                KeyError::ControlCharacter,
            ),
            (
                "namespace:v1:playground/polaris/playground/a..b",
                KeyError::EmptyComponent,
            ),
            (
                "namespace:v1:playground/polaris/playground/a.",
                KeyError::EmptyComponent,
            ),
            (
                "namespace:v1:playground/polaris/playground/",
                KeyError::EmptyComponent,
            ),
            (
                "namespace:v1:playground//playground/demo",
                KeyError::EmptyComponent,
            ),
            (
                "namespace:v1:playground/polaris/playground",
                KeyError::Format,
            ),
            (
                "namespace:v1:playground/polaris/playground/demo/x",
                KeyError::Format,
            ),
            (
                "namespace:v2:playground/polaris/playground/demo",
                KeyError::FormatVersion("v2".into()),
            ),
            (
                "Namespace:v1:playground/polaris/playground/demo",
                KeyError::Kind("Namespace".into()),
            ),
            (
                "dagster-asset:v1:a/b/c",
                KeyError::Kind("dagster-asset".into()),
            ),
            ("namespace", KeyError::Format),
            ("namespace:v1", KeyError::Format),
            (
                "column:v1:playground/polaris/playground/demo/2a986138-bc08-4996-a459-7c231a212055/0",
                KeyError::FieldId,
            ),
            (
                "column:v1:playground/polaris/playground/demo/2a986138-bc08-4996-a459-7c231a212055/02",
                KeyError::FieldId,
            ),
            (
                "column:v1:playground/polaris/playground/demo/2a986138-bc08-4996-a459-7c231a212055/+2",
                KeyError::FieldId,
            ),
            (
                "column:v1:playground/polaris/playground/demo/2a986138-bc08-4996-a459-7c231a212055/2147483648",
                KeyError::FieldId,
            ),
            (
                "table-version:v1:playground/polaris/playground/demo/2a986138-bc08-4996-a459-7c231a212055/-1",
                KeyError::SnapshotId,
            ),
        ];
        for (text, error) in cases {
            assert_eq!(text.parse::<CanonicalKey>().as_ref(), Err(error), "{text}");
        }
        assert_eq!(
            format!("{base}/demo/{}", TABLE_UUID.to_uppercase()).parse::<CanonicalKey>(),
            Err(KeyError::TableUuid(UuidError::NotCanonical))
        );
        assert_eq!(
            format!("{base}/demo/not-a-uuid").parse::<CanonicalKey>(),
            Err(KeyError::TableUuid(UuidError::Malformed))
        );
    }

    #[test]
    fn every_key_kind_reports_its_resource_kind() {
        let keys = [
            CanonicalKey::Catalog(playground()),
            CanonicalKey::Namespace(namespace(&["demo"])),
            CanonicalKey::PhysicalTable(events()),
            CanonicalKey::Column(ColumnKey::new(events(), 1).unwrap()),
            CanonicalKey::TableVersion(TableVersionKey::new(events(), 1).unwrap()),
        ];
        for key in keys {
            assert!(
                key.to_string()
                    .starts_with(&format!("{}:v1:", key.kind().name()))
            );
        }
    }
}
