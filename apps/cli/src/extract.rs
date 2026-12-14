//! `extract dbt`: the dbt metadata extractor (ADR-0014) on the command line.

use crate::UsageError;
use morrow_glow_connector_dbt::{CatalogMap, DbtArtifacts};
use morrow_glow_connector_sdk::{ArtifactSource, ExtractError, Timestamp};
use std::path::Path;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DbtArgs {
    pub target_dir: String,
    pub catalogs: String,
    pub environment: String,
    pub read_at: Option<Timestamp>,
}

/// Parses the options after `extract dbt`, each at most once, in any order.
pub fn parse_dbt(mut args: impl Iterator<Item = String>) -> Result<DbtArgs, UsageError> {
    let (mut target_dir, mut catalogs, mut environment, mut read_at) = (None, None, None, None);
    while let Some(option) = args.next() {
        let (slot, name): (&mut Option<String>, &'static str) = match option.as_str() {
            "--target-dir" => (&mut target_dir, "--target-dir"),
            "--catalogs" => (&mut catalogs, "--catalogs"),
            "--environment" => (&mut environment, "--environment"),
            "--read-at" => (&mut read_at, "--read-at"),
            _ => return Err(UsageError::Unexpected(option)),
        };
        if slot.is_some() {
            return Err(UsageError::Unexpected(option));
        }
        match args.next() {
            Some(value) if !value.is_empty() => *slot = Some(value),
            _ => return Err(UsageError::MissingValue(name)),
        }
    }
    let read_at = match read_at {
        None => None,
        Some(text) => {
            Some(Timestamp::parse(&text).ok_or(UsageError::InvalidValue("--read-at", text))?)
        }
    };
    Ok(DbtArgs {
        target_dir: target_dir.ok_or(UsageError::Required("--target-dir"))?,
        catalogs: catalogs.ok_or(UsageError::Required("--catalogs"))?,
        environment: environment.ok_or(UsageError::Required("--environment"))?,
        read_at,
    })
}

/// Extracts everything before anything is printed: on an error the caller
/// prints only the error.
pub fn run_dbt(args: &DbtArgs) -> Result<Vec<u8>, ExtractError> {
    let catalogs = CatalogMap::read(Path::new(&args.catalogs))?;
    let source = DbtArtifacts::new(Path::new(&args.target_dir), catalogs, &args.environment)?;
    let records = source.extract(args.read_at.unwrap_or_else(Timestamp::now))?;
    Ok(records.to_json_lines())
}
