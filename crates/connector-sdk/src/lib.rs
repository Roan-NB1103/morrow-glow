//! What the read-only metadata extractors share (ADR-0014): the
//! [`ArtifactSource`] trait, the records they emit, bounded and strict
//! reading of artifact files, and structured errors.
//!
//! Extractors read files that pipelines already write. They open no network
//! connection, need no credential and write nothing but their output.

mod artifact;
mod error;
mod record;
pub mod sha256;
mod time;

pub use artifact::{Artifact, ArtifactDir, MAX_ARTIFACT_BYTES, UniqueMap};
pub use error::{ErrorCode, ExtractError};
pub use record::{
    Attributes, Provenance, Records, Relation, RelationKind, Resource, TableLocator, Target,
};
pub use time::Timestamp;

/// A source of metadata that reads one set of artifacts (for dbt, the
/// target directory of one invocation) and returns its resources and
/// relations.
pub trait ArtifactSource {
    /// `read_at` goes into every record's provenance; the same artifacts and
    /// the same `read_at` give the same records.
    fn extract(&self, read_at: Timestamp) -> Result<Records, ExtractError>;
}
