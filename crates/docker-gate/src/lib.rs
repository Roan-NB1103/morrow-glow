//! Rules of the filter in front of the Docker API (ADR-0021 decision 16).
//!
//! Whoever can create a container through the Docker socket can mount the
//! host's `/` or run privileged, which is root on the host. The launchers (the
//! Dagster daemon, the dev session starter) therefore never get the socket:
//! they talk to the filter, and the filter forwards only the requests these
//! rules allow. This crate holds the rules (`route`, `create`, no I/O) and
//! the proxy that applies them ([`proxy`]).
//!
//! The rules allow the calls Dagster's `DockerRunLauncher` makes through
//! docker-py 7.2.0 (recorded in `tests/fixtures/`), and nothing else. A
//! container create must match the environment's [`Policy`] in every field
//! that can widen what the container reaches; a field the rules do not know
//! is refused unless it is `null`, so a field Docker adds later cannot pass
//! unseen.

mod create;
pub mod proxy;
mod route;

pub use create::check_create;
pub use route::{Action, Route, route};

use serde::Deserialize;
use std::collections::BTreeMap;

/// What one environment's launchers may create. Read from a JSON file per
/// environment; the limits are the environment's own, not this crate's.
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Policy {
    /// The environment name (`dev`, `staging`, `prod`).
    pub environment: String,
    /// The only image a container may use (local; pulls are refused).
    pub image: String,
    /// The entrypoint every container must have.
    pub entrypoint: Vec<String>,
    /// `uid:gid`, never root.
    pub user: String,
    /// Supplementary groups a container may join.
    #[serde(default)]
    pub group_add: Vec<String>,
    /// The environment's own Docker network, the only one a container joins.
    pub network: String,
    /// Labels every container must carry, with these values.
    pub labels: BTreeMap<String, String>,
    /// The volumes and secret files a container may mount.
    pub binds: Vec<Bind>,
    /// Paths where a tmpfs may be mounted (always `noexec,nosuid`).
    #[serde(default)]
    pub tmpfs: Vec<String>,
    /// The largest memory limit a container may ask for, in bytes.
    pub max_memory_bytes: u64,
    /// The largest process limit a container may ask for.
    pub max_pids: u64,
}

/// One mount a container may have: a named volume or a host file.
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bind {
    pub source: String,
    pub target: String,
    pub read_only: bool,
}

/// Why a request was refused. The text names the field, never a value that
/// could hold a secret (environment variables are not quoted).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Denial(pub String);

impl std::fmt::Display for Denial {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for Denial {}

fn deny<T>(reason: impl Into<String>) -> Result<T, Denial> {
    Err(Denial(reason.into()))
}
