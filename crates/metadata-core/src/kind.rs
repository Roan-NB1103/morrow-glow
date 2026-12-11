//! Resource kinds of the canonical resource graph.

use std::fmt;

/// A kind of resource in the canonical resource graph (`GRAND_DESIGN.md`,
/// "Canonical resource graph"). Each kind has a short prefix for
/// [`ResourceId`](crate::ResourceId) and a name for
/// [`CanonicalKey`](crate::CanonicalKey).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum ResourceKind {
    SourceSystem,
    Catalog,
    Namespace,
    PhysicalTable,
    Column,
    TableVersion,
    DbtModel,
    DltPipeline,
    DagsterAsset,
    JobRun,
    BusinessEntity,
    BusinessRelationship,
    SemanticMetric,
    Policy,
    Owner,
    DataContract,
}

impl ResourceKind {
    /// Every kind, in the order of `GRAND_DESIGN.md`.
    pub const ALL: [Self; 16] = [
        Self::SourceSystem,
        Self::Catalog,
        Self::Namespace,
        Self::PhysicalTable,
        Self::Column,
        Self::TableVersion,
        Self::DbtModel,
        Self::DltPipeline,
        Self::DagsterAsset,
        Self::JobRun,
        Self::BusinessEntity,
        Self::BusinessRelationship,
        Self::SemanticMetric,
        Self::Policy,
        Self::Owner,
        Self::DataContract,
    ];

    /// Prefix of the kind's [`ResourceId`](crate::ResourceId) text form:
    /// lowercase letters only, unique per kind.
    pub const fn prefix(self) -> &'static str {
        match self {
            Self::SourceSystem => "src",
            Self::Catalog => "cat",
            Self::Namespace => "ns",
            Self::PhysicalTable => "tbl",
            Self::Column => "col",
            Self::TableVersion => "tver",
            Self::DbtModel => "dbtm",
            Self::DltPipeline => "dltp",
            Self::DagsterAsset => "dasset",
            Self::JobRun => "run",
            Self::BusinessEntity => "bent",
            Self::BusinessRelationship => "brel",
            Self::SemanticMetric => "metric",
            Self::Policy => "policy",
            Self::Owner => "owner",
            Self::DataContract => "contract",
        }
    }

    /// Name of the kind in a [`CanonicalKey`](crate::CanonicalKey) and in the
    /// registry: lowercase words joined by `-`, unique per kind.
    pub const fn name(self) -> &'static str {
        match self {
            Self::SourceSystem => "source-system",
            Self::Catalog => "catalog",
            Self::Namespace => "namespace",
            Self::PhysicalTable => "physical-table",
            Self::Column => "column",
            Self::TableVersion => "table-version",
            Self::DbtModel => "dbt-model",
            Self::DltPipeline => "dlt-pipeline",
            Self::DagsterAsset => "dagster-asset",
            Self::JobRun => "job-run",
            Self::BusinessEntity => "business-entity",
            Self::BusinessRelationship => "business-relationship",
            Self::SemanticMetric => "semantic-metric",
            Self::Policy => "policy",
            Self::Owner => "owner",
            Self::DataContract => "data-contract",
        }
    }

    /// The kind with this [`prefix`](Self::prefix).
    pub fn from_prefix(prefix: &str) -> Option<Self> {
        Self::ALL.into_iter().find(|k| k.prefix() == prefix)
    }

    /// The kind with this [`name`](Self::name).
    pub fn from_name(name: &str) -> Option<Self> {
        Self::ALL.into_iter().find(|k| k.name() == name)
    }
}

impl fmt::Display for ResourceKind {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.name())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashSet;

    #[test]
    fn prefixes_and_names_are_unique_and_round_trip() {
        let prefixes: HashSet<_> = ResourceKind::ALL.iter().map(|k| k.prefix()).collect();
        let names: HashSet<_> = ResourceKind::ALL.iter().map(|k| k.name()).collect();
        assert_eq!(prefixes.len(), ResourceKind::ALL.len());
        assert_eq!(names.len(), ResourceKind::ALL.len());
        for kind in ResourceKind::ALL {
            assert_eq!(ResourceKind::from_prefix(kind.prefix()), Some(kind));
            assert_eq!(ResourceKind::from_name(kind.name()), Some(kind));
        }
    }

    #[test]
    fn prefixes_are_lowercase_letters_and_names_lowercase_words() {
        for kind in ResourceKind::ALL {
            assert!(
                kind.prefix().bytes().all(|b| b.is_ascii_lowercase()),
                "{kind:?}"
            );
            assert!(
                kind.name()
                    .bytes()
                    .all(|b| b.is_ascii_lowercase() || b == b'-')
                    && !kind.name().starts_with('-')
                    && !kind.name().ends_with('-'),
                "{kind:?}"
            );
        }
    }

    #[test]
    fn unknown_prefix_or_name_is_none() {
        assert_eq!(ResourceKind::from_prefix("table"), None);
        assert_eq!(ResourceKind::from_prefix("TBL"), None);
        assert_eq!(ResourceKind::from_name("table"), None);
        assert_eq!(ResourceKind::from_name(""), None);
    }
}
