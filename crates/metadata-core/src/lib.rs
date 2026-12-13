//! Canonical resource identifiers of the metadata registry (ADR-0007, accepted).
//!
//! Every resource in the canonical resource graph (`GRAND_DESIGN.md`) has two
//! identifiers:
//!
//! - a [`ResourceId`]: opaque, minted once by the registry (PostgreSQL 18
//!   `uuidv7()`), never derived from a name and never reused. Its text form
//!   carries the kind, for example `tbl_01936f4e-8c2a-7b3d-9e4f-0a1b2c3d4e5f`;
//! - a [`CanonicalKey`]: the resource's identity in its source system, built
//!   from native identifiers (for an Iceberg table: environment, connector,
//!   catalog, namespace and the table's `table-uuid`). Collectors use it to find
//!   the registry entry of what they observe. Display names are not part of it,
//!   so a renamed table keeps its key, and a dropped and recreated table gets a
//!   new one.
//!
//! Neither form contains the project name, so neither depends on the namespace
//! decision D001.

mod key;
mod kind;
mod uuid;

pub use key::{
    CanonicalKey, CatalogKey, ColumnKey, Component, DbtModelKey, DltPipelineKey, JobRunKey,
    KeyError, NamespaceKey, RunId, TableKey, TableVersionKey,
};
pub use kind::ResourceKind;
pub use uuid::{ResourceId, Uuid, UuidError};
