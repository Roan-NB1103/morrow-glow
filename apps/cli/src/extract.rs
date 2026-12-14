//! `extract dbt` and `extract dlt`: the metadata extractors (ADR-0014) on the
//! command line.

use crate::UsageError;
use morrow_glow_connector_dbt::{CatalogMap, DbtArtifacts};
use morrow_glow_connector_dlt::DltRun;
use morrow_glow_connector_sdk::{ArtifactSource, ExtractError, Timestamp};
use std::path::Path;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DbtArgs {
    pub target_dir: String,
    pub catalogs: String,
    pub environment: String,
    pub read_at: Option<Timestamp>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DltArgs {
    pub run_dir: String,
    pub environment: String,
    pub read_at: Option<Timestamp>,
}

/// Reads `NAME VALUE` pairs, each of `names` at most once, in any order, with
/// a non-empty value.
fn options<const N: usize>(
    mut args: impl Iterator<Item = String>,
    names: [&'static str; N],
) -> Result<[Option<String>; N], UsageError> {
    let mut values = [const { None }; N];
    while let Some(option) = args.next() {
        let Some(i) = names.iter().position(|n| *n == option) else {
            return Err(UsageError::Unexpected(option));
        };
        if values[i].is_some() {
            return Err(UsageError::Unexpected(option));
        }
        match args.next() {
            Some(value) if !value.is_empty() => values[i] = Some(value),
            _ => return Err(UsageError::MissingValue(names[i])),
        }
    }
    Ok(values)
}

fn read_at(value: Option<String>) -> Result<Option<Timestamp>, UsageError> {
    match value {
        None => Ok(None),
        Some(text) => Timestamp::parse(&text)
            .map(Some)
            .ok_or(UsageError::InvalidValue("--read-at", text)),
    }
}

/// Parses the options after `extract dbt`.
pub fn parse_dbt(args: impl Iterator<Item = String>) -> Result<DbtArgs, UsageError> {
    let [target_dir, catalogs, environment, time] = options(
        args,
        ["--target-dir", "--catalogs", "--environment", "--read-at"],
    )?;
    let read_at = read_at(time)?;
    Ok(DbtArgs {
        target_dir: target_dir.ok_or(UsageError::Required("--target-dir"))?,
        catalogs: catalogs.ok_or(UsageError::Required("--catalogs"))?,
        environment: environment.ok_or(UsageError::Required("--environment"))?,
        read_at,
    })
}

/// Parses the options after `extract dlt`.
pub fn parse_dlt(args: impl Iterator<Item = String>) -> Result<DltArgs, UsageError> {
    let [run_dir, environment, time] = options(args, ["--run-dir", "--environment", "--read-at"])?;
    let read_at = read_at(time)?;
    Ok(DltArgs {
        run_dir: run_dir.ok_or(UsageError::Required("--run-dir"))?,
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

/// As [`run_dbt`], for one dlt run directory.
pub fn run_dlt(args: &DltArgs) -> Result<Vec<u8>, ExtractError> {
    let source = DltRun::new(Path::new(&args.run_dir), &args.environment)?;
    let records = source.extract(args.read_at.unwrap_or_else(Timestamp::now))?;
    Ok(records.to_json_lines())
}
